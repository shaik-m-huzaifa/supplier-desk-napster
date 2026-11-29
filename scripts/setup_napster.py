#!/usr/bin/env python3
"""Register Supplier Desk tools, companions and agents with the Napster API.

Order: deploy the backend first (Napster calls tools at PUBLIC_URL), run this
script, then set the printed agent ids on the deployment and redeploy.

    python scripts/setup_napster.py check            # which base URL accepts the key
    python scripts/setup_napster.py stock [--search]  # browse stock companions
    python scripts/setup_napster.py setup [--dry-run] # register everything (safe to re-run)

Environment (or a .env file in the repo root):
    NAPSTER_API_KEY, PUBLIC_URL, FN_KEY_SUPPLIER, FN_KEY_CFO      required
    NAPSTER_BASE_URL          default https://companion-api.napster.com
    SUPPLIER_COMPANION_ID / CFO_COMPANION_ID   reuse a stock or existing companion
    SUPPLIER_PHOTO_URL / CFO_PHOTO_URL         photo used to create a new companion
    SUPPLIER_VOICE_ID / CFO_VOICE_ID           default coral / ash
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SUPPLIER_DESK_NO_AUTOAPP", "1")

import httpx  # noqa: E402

from app import personas  # noqa: E402
from app.tools import REGISTRY  # noqa: E402

CANDIDATE_BASES = ["https://companion-api.napster.com", "https://napster-api.napster.com"]

AGENTS = {
    "supplier": {
        "name": "Supplier Desk - Asha",
        "first": "Asha", "last": "Rao", "gender": "female",
        "description": personas.ASHA_DESCRIPTION, "instructions": personas.ASHA_INSTRUCTIONS,
        "companion_env": "SUPPLIER_COMPANION_ID", "photo_env": "SUPPLIER_PHOTO_URL",
        "voice_env": "SUPPLIER_VOICE_ID", "voice_default": "coral",
        "key_env": "FN_KEY_SUPPLIER", "agent_env": "SUPPLIER_AGENT_ID",
    },
    "cfo": {
        "name": "Supplier Desk - Dev",
        "first": "Dev", "last": "Menon", "gender": "male",
        "description": personas.DEV_DESCRIPTION, "instructions": personas.DEV_INSTRUCTIONS,
        "companion_env": "CFO_COMPANION_ID", "photo_env": "CFO_PHOTO_URL",
        "voice_env": "CFO_VOICE_ID", "voice_default": "ash",
        "key_env": "FN_KEY_CFO", "agent_env": "CFO_AGENT_ID",
    },
}


def load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(name: str, required: bool = False, default: str = "") -> str:
    v = os.environ.get(name, default).strip()
    if required and not v:
        sys.exit(f"Missing environment variable {name}")
    return v


class Napster:
    def __init__(self, base: str, key: str, dry_run: bool = False):
        self.base = base.rstrip("/")
        self.dry = dry_run
        self.http = httpx.Client(base_url=self.base, headers={"X-Api-Key": key}, timeout=30)

    def req(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        if self.dry and method != "GET":
            print(f"  [dry-run] {method} {path}\n{json.dumps(body, indent=2)[:1500]}")
            return {"id": f"dry-{path.strip('/').replace('/', '-')}"}
        r = self.http.request(method, path, json=body, params=params)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else {}

    def list_items(self, path: str, params: dict | None = None) -> list[dict]:
        if self.dry:
            return []
        data = self.req("GET", path, params=params)
        return data if isinstance(data, list) else data.get("items", [])


def cmd_check(_args) -> None:
    key = env("NAPSTER_API_KEY", required=True)
    bases = [env("NAPSTER_BASE_URL")] if env("NAPSTER_BASE_URL") else CANDIDATE_BASES
    for base in bases:
        try:
            r = httpx.get(f"{base}/public/agents", headers={"X-Api-Key": key}, timeout=15)
            print(f"{base}: HTTP {r.status_code}" + (" (key accepted)" if r.status_code < 400 else ""))
        except httpx.HTTPError as e:
            print(f"{base}: {e}")


def cmd_stock(args) -> None:
    api = Napster(env("NAPSTER_BASE_URL", default=CANDIDATE_BASES[0]), env("NAPSTER_API_KEY", required=True))
    params = {"pageSize": 50}
    if args.search:
        params["search"] = args.search
    for c in api.list_items("/public/companions/napster-stock", params):
        print(f"{c.get('id')}  {c.get('firstName', '')} {c.get('lastName', '')}  "
              f"{c.get('gender', '')}  {c.get('ethnicity', '')}  {c.get('headline', '') or ''}")


def register_functions(api: Napster, role: str, public_url: str, fn_key: str) -> list[str]:
    existing = {f.get("url"): f for f in api.list_items("/public/functions", {"pageSize": 200})}
    ids = []
    for name, tool in REGISTRY[role].items():
        url = f"{public_url}/fn/{fn_key}/{name}"
        body = {"data": {"name": name, "description": tool.description, "parameters": tool.parameters},
                "url": url, "flow": "explicit"}
        if url in existing:
            fid = existing[url]["id"]
            api.req("PUT", f"/public/functions/{fid}", body)
            print(f"  updated  {role}/{name} -> {fid}")
        else:
            try:
                fid = api.req("POST", "/public/functions", body)["id"]
            except RuntimeError as e:  # name clash across agents: prefix and retry
                if "recall" not in name and "remember" not in name:
                    raise
                print(f"  {name} clashed ({e}); retrying with a prefixed name")
                body["data"]["name"] = f"{'asha' if role == 'supplier' else 'dev'}_{name}"
                fid = api.req("POST", "/public/functions", body)["id"]
            print(f"  created  {role}/{name} -> {fid}")
        ids.append(fid)
    return ids


def ensure_companion(api: Napster, spec: dict) -> str:
    cid = env(spec["companion_env"])
    if cid:
        print(f"  using companion {cid}")
        return cid
    photo = env(spec["photo_env"])
    if not photo:
        sys.exit(f"Set {spec['companion_env']} (e.g. a stock companion id from `stock`) or {spec['photo_env']}.")
    cid = api.req("POST", "/public/companions", {
        "firstName": spec["first"], "lastName": spec["last"], "description": spec["description"],
        "pictureUrl": photo, "gender": spec["gender"],
    })["id"]
    print(f"  created companion {cid}; waiting for the avatar to be ready…")
    if api.dry:
        return cid
    deadline = time.time() + 900
    while time.time() < deadline:
        status = api.req("GET", f"/public/companions/{cid}").get("status")
        print(f"    status: {status}")
        if status == "readyToUse":
            return cid
        if status and "fail" in str(status).lower():
            sys.exit(f"Companion {cid} failed to build: {status}")
        time.sleep(15)
    sys.exit(f"Companion {cid} still not ready; re-run later with {spec['companion_env']}={cid}")


def ensure_agent(api: Napster, spec: dict, companion_id: str, function_ids: list[str]) -> str:
    body = {
        "companionId": companion_id,
        "name": spec["name"],
        "voiceId": env(spec["voice_env"], default=spec["voice_default"]),
        "functions": function_ids,
        "providerSettings": {"instructions": spec["instructions"]},
    }
    match = [a for a in api.list_items("/public/agents", {"search": spec["name"]}) if a.get("name") == spec["name"]]
    if match:
        aid = match[0]["id"]
        api.req("PATCH", f"/public/agents/{aid}", body)
        print(f"  updated agent {aid}")
    else:
        aid = api.req("POST", "/public/agents", body)["id"]
        print(f"  created agent {aid}")
    return aid


def cmd_setup(args) -> None:
    public_url = env("PUBLIC_URL", required=True).rstrip("/")
    if not public_url.startswith("https://") and not args.dry_run:
        sys.exit("PUBLIC_URL must be the deployed https:// URL; Napster calls tools there.")
    api = Napster(env("NAPSTER_BASE_URL", default=CANDIDATE_BASES[0]), env("NAPSTER_API_KEY", required=not args.dry_run),
                  dry_run=args.dry_run)
    out = {}
    for role, spec in AGENTS.items():
        print(f"\n== {spec['name']} ==")
        fn_ids = register_functions(api, role, public_url, env(spec["key_env"], required=True))
        companion = ensure_companion(api, spec)
        out[spec["agent_env"]] = ensure_agent(api, spec, companion, fn_ids)
    print("\nSet these on your deployment and redeploy:")
    for k, v in out.items():
        print(f"{k}={v}")


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    s = sub.add_parser("stock")
    s.add_argument("--search", default="")
    s.set_defaults(fn=cmd_stock)
    s = sub.add_parser("setup")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_setup)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
