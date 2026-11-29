"""Supplier Desk FastAPI app: agent tools, page APIs and static pages."""

from __future__ import annotations

import json
import logging
import os
import secrets
from collections import deque
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import memory, tools
from .args import extract_args, extract_trusted_session
from .config import Settings
from .db import init_db, session_scope
from .formatting import now_iso, pretty_date

log = logging.getLogger("supplier_desk")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
REDACT_KEYS = {"session_id", "phone_last4", tools.TRUSTED_SESSION}


class LoginBody(BaseModel):
    supplier_code: str = Field(max_length=40)
    phone_last4: str = Field(max_length=20)


class NoteBody(BaseModel):
    subject: str = Field(max_length=40)
    fact: str = Field(min_length=1, max_length=1000)
    type: str = "note"


class TokenBody(BaseModel):
    agent: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    init_db(settings.db_path)

    app = FastAPI(title="Supplier Desk", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    raw_calls: deque[dict] = deque(maxlen=25)

    def db():
        return session_scope(settings.db_path)

    @app.middleware("http")
    async def no_stale_assets(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # never leak stack traces
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse({"ok": False, "error": "Something went wrong on our side."}, status_code=500)

    # ------------------------------------------------------------------ tools

    @app.post("/fn/{key}/{tool_name}")
    async def call_tool(key: str, tool_name: str, request: Request):
        role = settings.role_for_key(key)
        if role is None:
            raise HTTPException(status_code=404, detail="Not found")

        body_bytes = await request.body()
        try:
            payload: Any = json.loads(body_bytes) if body_bytes.strip() else {}
        except ValueError:
            payload = body_bytes.decode("utf-8", "replace")
        if not payload and request.query_params:
            payload = dict(request.query_params)
        raw_calls.append({"at": now_iso(), "role": role, "tool": tool_name, "payload": payload})

        t = tools.get_tool(role, tool_name)
        if t is None:
            return {"ok": False, "error": f"Unknown tool '{tool_name}' for this agent."}

        args = {k: v for k, v in extract_args(payload).items() if not str(k).startswith("_")}
        trusted = extract_trusted_session(payload)
        if trusted and role == "supplier":
            args[tools.TRUSTED_SESSION] = trusted

        safe = {k: v for k, v in args.items() if k not in REDACT_KEYS}
        detail = t.summarize(safe) if t.summarize else ""
        try:
            with db() as conn:
                result = t.handler(conn, args)
                if role == "supplier" and tool_name != "verify_supplier":
                    sup = tools.session_supplier(conn, str(args.get(tools.TRUSTED_SESSION) or args.get("session_id") or ""))
                    detail = tools._detail(sup["id"] if sup else None, detail)
            ok, response = True, {"ok": True, "result": result}
        except tools.ToolError as e:
            ok, response = False, {"ok": False, "error": str(e)}
        except Exception:
            log.exception("Tool %s/%s failed", role, tool_name)
            ok, response = False, {"ok": False, "error": "Something went wrong on our side handling that request."}

        with db() as conn:
            conn.execute("INSERT INTO activity (at, agent, tool, detail, ok) VALUES (?,?,?,?,?)",
                         (now_iso(), tools.AGENT_NAMES[role], tool_name, detail if ok else
                          tools._detail(detail, response.get("error", "")[:80]), int(ok)))
        return response

    @app.get("/api/debug/calls")
    def debug_calls(key: str = ""):
        if not settings.admin_key or not secrets.compare_digest(key, settings.admin_key):
            raise HTTPException(status_code=404, detail="Not found")
        return {"calls": list(raw_calls)}

    # ----------------------------------------------------------- shared/meta

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/config")
    def config():
        return {
            "napster": {"supplier": settings.agent_configured("supplier"), "cfo": settings.agent_configured("cfo")},
            "photos": {"supplier": settings.supplier_photo_url or None, "cfo": settings.cfo_photo_url or None},
        }

    def require_session(session_id: str | None):
        with db() as conn:
            sup = tools.session_supplier(conn, session_id or "")
        if sup is None:
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        return sup

    @app.post("/api/napster/token")
    async def napster_token(body: TokenBody, x_session_id: str | None = Header(default=None)):
        role = body.agent
        if role not in ("supplier", "cfo"):
            raise HTTPException(status_code=400, detail="Unknown agent")
        if not settings.agent_configured(role):
            raise HTTPException(status_code=503, detail="Agent not connected")
        payload: dict[str, Any] = {"channelType": "webrtc"}
        if role == "supplier":
            sup = require_session(x_session_id)
            payload["externalClientId"] = sup["id"]
            payload["externalClientProfile"] = {
                "session_id": x_session_id, "supplier_id": sup["id"], "supplier_name": sup["name"],
                "contact": sup["contact"], "languages": sup["language"],
            }
        else:
            payload["externalClientId"] = "kaveri-cfo"
        agent_id = settings.supplier_agent_id if role == "supplier" else settings.cfo_agent_id
        url = f"{settings.napster_base_url}/public/agents/{agent_id}/connections"
        headers = {"X-Api-Key": settings.napster_api_key}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(url, headers=headers, json=payload)
                if r.status_code in (400, 422):  # retry with the minimal documented body
                    r = await client.post(url, headers=headers, json={"channelType": "webrtc"})
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Could not reach Napster")
        if r.status_code >= 400:
            log.warning("Napster connection failed: %s %s", r.status_code, r.text[:300])
            raise HTTPException(status_code=502, detail=f"Napster refused the connection ({r.status_code})")
        data = r.json()
        token = data.get("token") or (data.get("data") or {}).get("token")
        if not token:
            raise HTTPException(status_code=502, detail="Napster returned no token")
        return {"token": token}

    # ---------------------------------------------------------------- portal

    @app.post("/api/portal/login")
    def portal_login(body: LoginBody):
        with db() as conn:
            try:
                result = tools.verify_supplier(conn, body.model_dump())
            except tools.ToolError as e:
                raise HTTPException(status_code=401, detail=str(e))
            conn.execute("UPDATE sessions SET channel = 'portal' WHERE token = ?", (result["session_id"],))
        return result

    @app.post("/api/portal/logout")
    def portal_logout(x_session_id: str | None = Header(default=None)):
        if x_session_id:
            with db() as conn:  # end the session but keep it for conversation counts
                conn.execute("UPDATE sessions SET token = 'ended-' || token WHERE token = ?", (x_session_id,))
        return {"ok": True}

    @app.get("/api/portal/state")
    def portal_state(x_session_id: str | None = Header(default=None)):
        sup = require_session(x_session_id)
        with db() as conn:
            rows = conn.execute("SELECT * FROM invoices WHERE supplier_id = ? ORDER BY invoice_date DESC",
                                (sup["id"],)).fetchall()
            updates = memory.read_for_supplier(conn, sup["id"])
        return {"supplier": tools.supplier_public(sup), "invoices": [tools.invoice_view(r) for r in rows],
                "updates": updates}

    # ------------------------------------------------------------------- cfo

    @app.get("/api/cfo/briefing")
    def cfo_briefing():
        with db() as conn:
            return tools.build_briefing(conn)

    # ------------------------------------------------------------------ team

    @app.get("/api/team/memory")
    def team_memory():
        with db() as conn:
            return {"entries": memory.read_for_role(conn, memory.AP_TEAM, limit=200)}

    @app.get("/api/team/suppliers")
    def team_suppliers():
        with db() as conn:
            rows = conn.execute("SELECT id, name, msme, priority FROM suppliers ORDER BY name").fetchall()
        return {"suppliers": [dict(r) for r in rows]}

    @app.post("/api/team/notes")
    def team_note(body: NoteBody):
        with db() as conn:
            subject = body.subject.strip()
            if subject != "org" and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (subject,)).fetchone():
                raise HTTPException(status_code=400, detail="Unknown supplier")
            mtype = memory.normalize_type(body.type, "note", ("note", "dispute", "commitment", "preference"))
            mid = memory.write(conn, author=memory.AP_TEAM, subject=subject, fact=body.fact, type=mtype,
                               visibility="internal")
        return {"ok": True, "id": mid}

    @app.post("/api/team/release/{memory_id}")
    def team_release(memory_id: int):
        with db() as conn:
            try:
                entry = memory.release(conn, memory_id, by=memory.AP_TEAM)
            except memory.MemoryNotFound as e:
                raise HTTPException(status_code=404, detail=str(e))
            except memory.MemoryForbidden as e:
                raise HTTPException(status_code=403, detail=str(e))
        return {"ok": True, "id": entry["id"], "released_at": pretty_date(entry["released_at"])}

    @app.get("/api/team/activity")
    def team_activity():
        with db() as conn:
            rows = conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 60").fetchall()
        return {"activity": [dict(r) for r in rows]}

    @app.post("/api/admin/reset")
    def reset_demo():
        init_db(settings.db_path, force_reseed=True)
        return {"ok": True}

    # ----------------------------------------------------------------- pages

    def page(name: str):
        return FileResponse(STATIC_DIR / name, headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    def index():
        return page("index.html")

    @app.get("/portal", include_in_schema=False)
    def portal():
        return page("portal.html")

    @app.get("/cfo", include_in_schema=False)
    def cfo():
        return page("cfo.html")

    @app.get("/team", include_in_schema=False)
    def team():
        return page("team.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
app = create_app() if os.environ.get("SUPPLIER_DESK_NO_AUTOAPP") != "1" else None
