"""Tools the two agents call. Each tool's JSON schema and handler live together
here; the setup script reads the schemas from this registry.

Every handler returns a plain result or raises ToolError with a message the
agent can read aloud. The HTTP layer wraps these as {"ok": ..., ...}.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from . import memory
from .formatting import (
    MSME_DEADLINE_DAYS,
    inr,
    iso_days_ago,
    next_friday,
    next_weekday,
    now_iso,
    pretty_date,
    rupees_in_words,
    today,
)

SESSION_TTL = timedelta(hours=2)


class ToolError(Exception):
    """An expected failure, explained to the agent in plain words."""


@dataclass
class Tool:
    role: str  # "supplier" (Asha) or "cfo" (Dev)
    name: str
    description: str
    parameters: dict
    handler: Callable[[sqlite3.Connection, dict], Any]
    summarize: Callable[[dict], str] | None = None


REGISTRY: dict[str, dict[str, Tool]] = {"supplier": {}, "cfo": {}}
AGENT_NAMES = {"supplier": "Asha", "cfo": "Dev"}


def tool(role: str, name: str, description: str, properties: dict, required: list[str] | None = None,
         summarize: Callable[[dict], str] | None = None):
    params = {"type": "object", "properties": properties, "required": required or []}

    def deco(fn):
        REGISTRY[role][name] = Tool(role, name, description, params, fn, summarize)
        return fn

    return deco


def get_tool(role: str, name: str) -> Tool | None:
    return REGISTRY.get(role, {}).get(name)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

S = {"type": "string"}
B = {"type": "boolean"}
SESSION = {"type": "string", "description": "The session_id from the portal context message or from verify_supplier."}


def _str(args: dict, key: str, *, required: bool = True) -> str:
    v = args.get(key)
    if v is None or str(v).strip() == "":
        if required:
            raise ToolError(f"Missing required parameter '{key}'.")
        return ""
    return str(v).strip()


def _bool(args: dict, key: str, default: bool | None = None) -> bool | None:
    v = args.get(key)
    if isinstance(v, bool):
        return v
    if v is None or str(v).strip() == "":
        return default
    s = str(v).strip().lower()
    if s in ("true", "yes", "y", "1", "on"):
        return True
    if s in ("false", "no", "n", "0", "off"):
        return False
    return default


def normalize_supplier_code(code: str) -> str:
    digits = re.sub(r"\D", "", code or "")
    return f"SUP-{int(digits):03d}" if digits else ""


def normalize_doc_number(value: str, prefix: str) -> str:
    """'inv 4471', 'INV4471', '4471' -> 'INV-4471'."""
    digits = re.sub(r"\D", "", value or "")
    return f"{prefix}-{digits}" if digits else ""


def create_session(conn: sqlite3.Connection, supplier_id: str, channel: str) -> str:
    token = secrets.token_urlsafe(24)
    conn.execute(
        "INSERT INTO sessions (token, supplier_id, channel, created_at) VALUES (?,?,?,?)",
        (token, supplier_id, channel, now_iso()),
    )
    return token


def session_supplier(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    if not token or token.startswith("seed-"):
        return None
    row = conn.execute(
        "SELECT s.*, ses.created_at AS session_created FROM sessions ses JOIN suppliers s ON s.id = ses.supplier_id "
        "WHERE ses.token = ?",
        (token,),
    ).fetchone()
    if row is None:
        return None
    if datetime.now(timezone.utc) - datetime.fromisoformat(row["session_created"]) > SESSION_TTL:
        return None
    return row


TRUSTED_SESSION = "_trusted_session_id"


def _require_session(conn: sqlite3.Connection, args: dict) -> sqlite3.Row:
    # A session id that Napster passes in the call metadata (set by our backend when it opened the
    # connection) wins over whatever the model typed. The HTTP layer strips "_" keys from model args.
    token = str(args.get(TRUSTED_SESSION) or args.get("session_id") or "").strip()
    sup = session_supplier(conn, token)
    if sup is None:
        raise ToolError(
            "This session is not verified or has expired. Ask the supplier for their supplier code and the last "
            "four digits of their registered phone number, then call verify_supplier."
        )
    return sup


def supplier_public(row: sqlite3.Row) -> dict:
    return {
        "supplier_id": row["id"],
        "name": row["name"],
        "contact": row["contact"],
        "languages": row["language"],
        "city": row["city"],
    }


def invoice_view(row: sqlite3.Row) -> dict:
    return {
        "invoice": row["number"],
        "amount": row["amount"],
        "amount_display": inr(row["amount"]),
        "amount_spoken": rupees_in_words(row["amount"]),
        "invoice_date": pretty_date(row["invoice_date"]),
        "status": row["status"],
        "reason": row["reason"],
        "payment_date": pretty_date(row["payment_date"]),
        "po_on_invoice": row["po_on_invoice"],
    }


def _age(invoice_date: str, ref: date | None = None) -> int:
    return ((ref or today()) - date.fromisoformat(invoice_date)).days


def _resolve_supplier(conn: sqlite3.Connection, value: str) -> sqlite3.Row:
    code = normalize_supplier_code(value) if re.search(r"\d", value) else ""
    if code:
        row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (code,)).fetchone()
        if row:
            return row
    rows = conn.execute("SELECT * FROM suppliers WHERE name LIKE ? ORDER BY name", (f"%{value}%",)).fetchall()
    if len(rows) == 1:
        return rows[0]
    if len(rows) > 1:
        raise ToolError("More than one supplier matches: " + ", ".join(f"{r['name']} ({r['id']})" for r in rows[:5]))
    raise ToolError(f"No supplier found for '{value}'. Use find_supplier to look up the id.")


def _detail(*parts: Any) -> str:
    return " · ".join(str(p) for p in parts if p not in (None, ""))[:160]


# ---------------------------------------------------------------------------
# Asha's tools (supplier-facing)
# ---------------------------------------------------------------------------

VERIFY_ERROR = (
    "I couldn't verify those details. Please check the supplier code and the last four digits of the "
    "registered phone number."
)
INVOICE_NOT_FOUND = "I couldn't find that invoice for your company. Please check the invoice number."


@tool("supplier", "verify_supplier",
      "Verify a supplier before sharing any invoice information. Only needed when no session_id was provided by "
      "the portal. Returns a session_id to pass to every other tool.",
      {"supplier_code": {"type": "string", "description": "Supplier code, e.g. SUP-014."},
       "phone_last4": {"type": "string", "description": "Last four digits of the supplier's registered phone number."}},
      ["supplier_code", "phone_last4"],
      summarize=lambda a: _detail(normalize_supplier_code(str(a.get("supplier_code", "")))))
def verify_supplier(conn, args):
    code = normalize_supplier_code(_str(args, "supplier_code"))
    phone = re.sub(r"\D", "", _str(args, "phone_last4"))[-4:]
    row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (code,)).fetchone()
    if row is None or len(phone) != 4 or not secrets.compare_digest(row["phone_last4"], phone):
        raise ToolError(VERIFY_ERROR)
    token = create_session(conn, row["id"], "voice")
    return {"session_id": token, **supplier_public(row)}


@tool("supplier", "list_invoices",
      "List the verified supplier's open invoices (status, amount, dates, rejection reason).",
      {"session_id": SESSION,
       "include_paid": {"type": "boolean", "description": "Also include paid invoices. Default false."}},
      ["session_id"])
def list_invoices(conn, args):
    sup = _require_session(conn, args)
    include_paid = _bool(args, "include_paid", False)
    sql = "SELECT * FROM invoices WHERE supplier_id = ?" + ("" if include_paid else " AND status != 'paid'")
    rows = conn.execute(sql + " ORDER BY invoice_date DESC", (sup["id"],)).fetchall()
    return {"supplier": sup["name"], "invoices": [invoice_view(r) for r in rows]}


@tool("supplier", "get_invoice",
      "Get one invoice for the verified supplier, including its status, payment date and any rejection reason.",
      {"session_id": SESSION, "invoice_number": {"type": "string", "description": "e.g. INV-4471"}},
      ["session_id", "invoice_number"],
      summarize=lambda a: _detail(normalize_doc_number(str(a.get("invoice_number", "")), "INV")))
def get_invoice(conn, args):
    sup = _require_session(conn, args)
    number = normalize_doc_number(_str(args, "invoice_number"), "INV")
    row = conn.execute("SELECT * FROM invoices WHERE number = ? AND supplier_id = ?", (number, sup["id"])).fetchone()
    if row is None:
        raise ToolError(INVOICE_NOT_FOUND)
    view = invoice_view(row)
    if row["status"] == "rejected":
        view["how_to_fix"] = (
            "Give the correct purchase order number for this invoice; it can be resubmitted right away with "
            "resubmit_invoice."
        )
    return view


@tool("supplier", "resubmit_invoice",
      "Resubmit a rejected invoice with a corrected purchase order number. On success the invoice is scheduled "
      "for payment and the supplier sees the update.",
      {"session_id": SESSION, "invoice_number": {"type": "string", "description": "e.g. INV-4471"},
       "corrected_po": {"type": "string", "description": "The correct purchase order number, e.g. PO-88213"}},
      ["session_id", "invoice_number", "corrected_po"],
      summarize=lambda a: _detail(normalize_doc_number(str(a.get("invoice_number", "")), "INV"),
                                  normalize_doc_number(str(a.get("corrected_po", "")), "PO")))
def resubmit_invoice(conn, args):
    sup = _require_session(conn, args)
    number = normalize_doc_number(_str(args, "invoice_number"), "INV")
    po_number = normalize_doc_number(_str(args, "corrected_po"), "PO")
    inv = conn.execute("SELECT * FROM invoices WHERE number = ? AND supplier_id = ?", (number, sup["id"])).fetchone()
    if inv is None:
        raise ToolError(INVOICE_NOT_FOUND)
    if inv["status"] != "rejected":
        raise ToolError(f"{number} is not rejected (its status is {inv['status'].replace('_', ' ')}), so it doesn't "
                        "need to be resubmitted.")
    po = conn.execute("SELECT * FROM purchase_orders WHERE number = ? AND supplier_id = ?",
                      (po_number, sup["id"])).fetchone()
    if po is None:
        raise ToolError(f"{po_number or 'That number'} is not an open purchase order for your company. "
                        "Please check the PO number.")
    used = conn.execute(
        "SELECT number FROM invoices WHERE po_on_invoice = ? AND number != ? AND status != 'rejected'",
        (po_number, number),
    ).fetchone()
    if used:
        raise ToolError(f"{po_number} has already been invoiced on {used['number']}. Please check the PO number.")
    if po["amount"] < inv["amount"]:
        raise ToolError(f"{po_number} is for {inr(po['amount'])}, which does not cover the invoice amount of "
                        f"{inr(inv['amount'])}. Please check the PO number.")

    pay = next_weekday(today()) if sup["priority"] else next_friday(today())
    conn.execute(
        "UPDATE invoices SET po_on_invoice = ?, status = 'scheduled', reason = NULL, payment_date = ? WHERE number = ?",
        (po_number, pay.isoformat(), number),
    )
    # Rule 2: the server itself writes a factual status line for the supplier.
    line = f"{number} resubmitted with corrected {po_number}; scheduled for payment on {pretty_date(pay)}."
    memory.write(conn, author=memory.SYSTEM, subject=sup["id"], fact=line, type="note", visibility="external")
    return {
        "invoice": number,
        "status": "scheduled",
        "payment_date": pretty_date(pay),
        "amount_display": inr(inv["amount"]),
        "amount_spoken": rupees_in_words(inv["amount"]),
        "priority_payment": bool(sup["priority"]),
        "message": line,
    }


@tool("supplier", "recall",
      "Recall updates that Kaveri Motors has shared with this supplier (decisions, status changes). Call this at "
      "the start of every conversation.",
      {"session_id": SESSION, "query": {"type": "string", "description": "Optional topic to focus on."}},
      ["session_id"],
      summarize=lambda a: _detail(a.get("query")))
def supplier_recall(conn, args):
    sup = _require_session(conn, args)
    items = memory.read_for_supplier(conn, sup["id"], _str(args, "query", required=False) or None)
    return {"supplier": sup["name"], "updates": items,
            "note": "These are the only updates you may share. Do not speculate about anything else said internally."}


ASHA_TYPES = ("note", "dispute", "commitment", "preference")


@tool("supplier", "remember",
      "Record something the supplier committed to or disputed, or how they feel (repeat calls, frustration, "
      "urgency). Stored for the finance team only.",
      {"session_id": SESSION, "fact": {"type": "string", "description": "One clear sentence."},
       "type": {"type": "string", "enum": list(ASHA_TYPES)}},
      ["session_id", "fact"],
      summarize=lambda a: _detail(a.get("type"), str(a.get("fact", ""))[:100]))
def supplier_remember(conn, args):
    sup = _require_session(conn, args)
    mtype = memory.normalize_type(args.get("type"), "note", ASHA_TYPES)
    # Whatever visibility or subject the model passes is ignored (rule 1).
    mid = memory.write(conn, author=memory.ASHA, subject=sup["id"], fact=_str(args, "fact"), type=mtype,
                       visibility="internal", verified_supplier=sup["id"])
    return {"saved": True, "id": mid, "shared_with": "Kaveri Motors finance team"}


@tool("supplier", "escalate_to_ap_team",
      "Hand the conversation to the accounts payable team when you can't resolve it or the supplier asks for a "
      "person. Include a full summary so the supplier never has to repeat themselves.",
      {"session_id": SESSION, "summary": {"type": "string", "description": "Who, which invoices, what was asked, "
                                                                            "what was tried, what is needed."}},
      ["session_id", "summary"],
      summarize=lambda a: _detail(str(a.get("summary", ""))[:100]))
def escalate_to_ap_team(conn, args):
    sup = _require_session(conn, args)
    mid = memory.write(conn, author=memory.ASHA, subject=sup["id"], fact=_str(args, "summary"), type="escalation",
                       visibility="internal", verified_supplier=sup["id"])
    return {"escalated": True, "reference": f"ESC-{mid:04d}",
            "message": "The accounts payable team has the full summary and will follow up."}


# ---------------------------------------------------------------------------
# Dev's tools (CFO-facing)
# ---------------------------------------------------------------------------

def build_briefing(conn: sqlite3.Connection) -> dict:
    t = today()
    week_ago = iso_days_ago(7)
    names = {r["id"]: r for r in conn.execute("SELECT * FROM suppliers")}

    contacts: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT supplier_id, COUNT(*) AS n, MAX(created_at) AS last FROM sessions WHERE created_at >= ? "
        "GROUP BY supplier_id ORDER BY n DESC, last DESC", (week_ago,)
    ):
        contacts[r["supplier_id"]] = {"supplier_id": r["supplier_id"], "supplier": names[r["supplier_id"]]["name"],
                                      "conversations": r["n"], "last_contact": pretty_date(r["last"])}

    unpaid = conn.execute("SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS n FROM invoices "
                          "WHERE status != 'paid'").fetchone()

    msme = []
    for r in conn.execute(
        "SELECT i.* FROM invoices i JOIN suppliers s ON s.id = i.supplier_id "
        "WHERE s.msme = 1 AND i.status NOT IN ('paid', 'scheduled')"
    ):
        age = _age(r["invoice_date"], t)
        if age < 30:
            continue
        s = names[r["supplier_id"]]
        msme.append({
            "supplier_id": s["id"], "supplier": s["name"], "city": s["city"], "invoice": r["number"],
            "amount": r["amount"], "amount_display": inr(r["amount"]), "amount_spoken": rupees_in_words(r["amount"]),
            "invoice_date": pretty_date(r["invoice_date"]), "age_days": age, "days_left": MSME_DEADLINE_DAYS - age,
            "status": r["status"], "reason": r["reason"], "priority": bool(s["priority"]),
            "conversations_last_7_days": contacts.get(s["id"], {}).get("conversations", 0),
        })
    msme.sort(key=lambda x: (x["days_left"], -x["amount"]))

    blocked = []
    for r in conn.execute("SELECT * FROM invoices WHERE status IN ('rejected', 'on_hold') ORDER BY invoice_date"):
        s = names[r["supplier_id"]]
        blocked.append({
            "supplier_id": s["id"], "supplier": s["name"], "msme": bool(s["msme"]), "invoice": r["number"],
            "amount": r["amount"], "amount_display": inr(r["amount"]), "status": r["status"], "reason": r["reason"],
            "age_days": _age(r["invoice_date"], t),
        })

    flagged = []
    for r in conn.execute(
        "SELECT * FROM memory WHERE type IN ('escalation', 'dispute') AND created_at >= ? ORDER BY created_at DESC",
        (week_ago,),
    ):
        flagged.append({
            "supplier": names[r["subject"]]["name"] if r["subject"] in names else r["subject"],
            "type": r["type"], "fact": r["fact"], "layer": memory.LAYER_LABELS[r["visibility"]],
            "author": memory.AUTHOR_LABELS.get(r["author"], r["author"]), "date": pretty_date(r["created_at"]),
        })

    headline = None
    if msme:
        top = msme[0]
        n = top["conversations_last_7_days"]
        headline = (f"Most urgent: {top['supplier']} (MSME), {top['invoice']} for {top['amount_display']}, "
                    f"{top['days_left']} days left to the 45-day MSME deadline; status {top['status']}"
                    + (f" ({top['reason'].rstrip('.')})" if top["reason"] else "")
                    + f"; {n} conversation{'s' if n != 1 else ''} with us in the last 7 days.")

    return {
        "as_of": pretty_date(t),
        "headline": headline,
        "total_unpaid": unpaid["total"],
        "total_unpaid_display": inr(unpaid["total"]),
        "unpaid_invoice_count": unpaid["n"],
        "msme_near_deadline": msme,
        "blocked_invoices": blocked,
        "supplier_contacts_last_7_days": list(contacts.values()),
        "escalations_and_disputes_last_7_days": flagged,
    }


@tool("cfo", "get_supplier_briefing",
      "Today's accounts payable briefing: total unpaid, MSME invoices nearing the 45-day deadline (most urgent "
      "first), blocked invoices with reasons, supplier conversations this week, and recent escalations/disputes.",
      {})
def get_supplier_briefing(conn, args):
    return build_briefing(conn)


@tool("cfo", "find_supplier", "Find suppliers by partial name; returns their ids.",
      {"name": {"type": "string", "description": "Part of the supplier's name."}}, ["name"],
      summarize=lambda a: _detail(a.get("name")))
def find_supplier(conn, args):
    q = _str(args, "name")
    rows = conn.execute("SELECT * FROM suppliers WHERE name LIKE ? OR id = ? ORDER BY name LIMIT 10",
                        (f"%{q}%", normalize_supplier_code(q))).fetchall()
    return {"matches": [{"supplier_id": r["id"], "name": r["name"], "city": r["city"], "msme": bool(r["msme"]),
                         "priority": bool(r["priority"])} for r in rows]}


@tool("cfo", "recall",
      "Recall what suppliers, Asha and the finance team have said, across all layers. Use subject 'org' for "
      "company-wide decisions.",
      {"subject": {"type": "string", "description": "Supplier id (e.g. SUP-014), supplier name, or 'org'. Optional."},
       "query": {"type": "string", "description": "Optional topic to focus on."}},
      summarize=lambda a: _detail(a.get("subject"), a.get("query")))
def cfo_recall(conn, args):
    subject = _str(args, "subject", required=False)
    if subject and subject.lower() not in ("org", "all", "*"):
        subject = _resolve_supplier(conn, subject)["id"]
    elif subject.lower() in ("all", "*"):
        subject = ""
    else:
        subject = subject.lower()
    return {"entries": memory.read_for_role(conn, memory.CFO, subject=subject or None,
                                            query=_str(args, "query", required=False) or None, limit=25)}


@tool("cfo", "remember",
      "Record a CFO decision or note. Visibility: 'exec' (CFO only, default), 'internal' (finance team) or "
      "'external' (shared with the supplier). Never share anything that criticizes the supplier or reveals the "
      "company's cash position.",
      {"subject": {"type": "string", "description": "Supplier id or name, or 'org' for company-wide."},
       "fact": {"type": "string"},
       "type": {"type": "string", "enum": ["decision", "note", "commitment", "preference", "dispute"]},
       "visibility": {"type": "string", "enum": ["exec", "internal", "external"]}},
      ["subject", "fact"],
      summarize=lambda a: _detail(a.get("subject"), a.get("visibility") or "exec", str(a.get("fact", ""))[:80]))
def cfo_remember(conn, args):
    raw_subject = _str(args, "subject")
    subject = "org" if raw_subject.lower() in ("org", "organization", "company", "all") else \
        _resolve_supplier(conn, raw_subject)["id"]
    try:
        vis = memory.normalize_visibility(args.get("visibility"), "exec")
    except ValueError as e:
        raise ToolError(str(e))
    mtype = memory.normalize_type(args.get("type"), "decision")
    try:
        mid = memory.write(conn, author=memory.CFO, subject=subject, fact=_str(args, "fact"), type=mtype,
                           visibility=vis)
    except memory.MemoryForbidden as e:
        raise ToolError(str(e) + " Store it as 'internal' or 'exec' instead.")
    return {"saved": True, "id": mid, "subject": subject, "layer": memory.LAYER_LABELS[vis]}


@tool("cfo", "set_payment_priority",
      "Set or clear payment priority for a supplier. Priority suppliers are paid on the next weekday run instead "
      "of the Friday run. If tell_supplier is true the decision is shared with the supplier; otherwise it stays "
      "CFO only. If the CFO didn't say, ask; if still unclear, use false.",
      {"supplier_id": {"type": "string", "description": "Supplier id (e.g. SUP-014) or name."},
       "priority": {"type": "boolean"},
       "tell_supplier": {"type": "boolean", "description": "Share this decision with the supplier."},
       "note": {"type": "string", "description": "Optional context for the decision. Must be suitable for the "
                                                 "supplier to hear if tell_supplier is true."}},
      ["supplier_id", "priority", "tell_supplier"],
      summarize=lambda a: _detail(a.get("supplier_id"), f"priority={a.get('priority')}",
                                  f"tell_supplier={a.get('tell_supplier')}"))
def set_payment_priority(conn, args):
    sup = _resolve_supplier(conn, _str(args, "supplier_id"))
    priority = _bool(args, "priority")
    if priority is None:
        raise ToolError("Say whether priority should be on (true) or off (false).")
    tell = bool(_bool(args, "tell_supplier", False))
    note = _str(args, "note", required=False)
    conn.execute("UPDATE suppliers SET priority = ? WHERE id = ?", (int(priority), sup["id"]))
    if priority:
        fact = (f"Kaveri Motors' CFO has given {sup['name']} payment priority: approved and resubmitted invoices "
                "will be paid in the next weekday payment run.")
    else:
        fact = f"Payment priority for {sup['name']} has ended; invoices return to the standard Friday payment run."
    if note:
        fact += f" {note.rstrip('.')}."
    vis = "external" if tell else "exec"
    mid = memory.write(conn, author=memory.CFO, subject=sup["id"], fact=fact, type="decision", visibility=vis)
    return {"supplier_id": sup["id"], "supplier": sup["name"], "priority": priority,
            "decision_id": mid, "layer": memory.LAYER_LABELS[vis], "recorded": fact}
