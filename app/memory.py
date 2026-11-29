"""Org memory with visibility layers.

Information flows up freely, and flows down only when someone releases it.

    external  "Shared with supplier"  Asha (verified supplier only), AP team, CFO
    internal  "Finance team"          AP team, CFO
    exec      "CFO only"              CFO

Every rule here is enforced on the server, whatever the model asks for.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .db import MEMORY_TYPES
from .formatting import now_iso, pretty_date

# Authors (who wrote an entry). The role is decided by the server, never the model.
ASHA = "asha"
CFO = "cfo"
AP_TEAM = "ap_team"
SYSTEM = "system"

LAYER_LABELS = {"external": "Shared with supplier", "internal": "Finance team", "exec": "CFO only"}
AUTHOR_LABELS = {ASHA: "Asha (supplier desk)", CFO: "CFO", AP_TEAM: "AP team", SYSTEM: "System"}
READABLE = {
    ASHA: ("external",),
    AP_TEAM: ("external", "internal"),
    CFO: ("external", "internal", "exec"),
}

_VIS_ALIASES = {
    "external": "external", "shared": "external", "supplier": "external", "shared with supplier": "external",
    "public": "external", "internal": "internal", "finance": "internal", "finance team": "internal",
    "team": "internal", "exec": "exec", "executive": "exec", "cfo": "exec", "cfo only": "exec", "private": "exec",
}


class MemoryForbidden(Exception):
    """The caller's role may not perform this write or release."""


class MemoryNotFound(Exception):
    pass


def normalize_visibility(value: Any, default: str) -> str:
    if value is None or str(value).strip() == "":
        return default
    v = _VIS_ALIASES.get(str(value).strip().lower())
    if v is None:
        raise ValueError(f"Unknown visibility '{value}'. Use external, internal or exec.")
    return v


def normalize_type(value: Any, default: str, allowed: tuple[str, ...] = MEMORY_TYPES) -> str:
    v = str(value or "").strip().lower()
    return v if v in allowed else default


def write(
    conn: sqlite3.Connection,
    *,
    author: str,
    subject: str,
    fact: str,
    type: str,
    visibility: str,
    verified_supplier: str | None = None,
) -> int:
    """Store an entry, applying the write rules for the author's role."""
    fact = (fact or "").strip()
    if not fact:
        raise ValueError("The fact to remember is empty.")
    if len(fact) > 2000:
        fact = fact[:2000]

    if author == ASHA:
        # Rule 1: Asha's writes are always internal and about the verified supplier.
        if not verified_supplier:
            raise MemoryForbidden("Asha can only write about a verified supplier.")
        subject = verified_supplier
        visibility = "internal"
    elif author == AP_TEAM:
        # Rule 4: the AP team adds internal notes only.
        if visibility != "internal":
            raise MemoryForbidden("The AP team can only add Finance team notes.")
    elif author not in (CFO, SYSTEM):
        raise MemoryForbidden("Unknown author role.")

    # Rule 5: org-wide entries never reach a supplier.
    if subject == "org" and visibility == "external":
        raise MemoryForbidden("Organization-wide entries cannot be shared with a supplier.")

    cur = conn.execute(
        "INSERT INTO memory (subject, fact, type, visibility, author, created_at) VALUES (?,?,?,?,?,?)",
        (subject, fact, type, visibility, author, now_iso()),
    )
    return int(cur.lastrowid)


def release(conn: sqlite3.Connection, memory_id: int, *, by: str) -> dict:
    """Release an internal entry to the supplier (external). AP team or CFO only."""
    row = conn.execute("SELECT * FROM memory WHERE id = ?", (memory_id,)).fetchone()
    if row is None:
        raise MemoryNotFound("No such memory entry.")
    if by not in (AP_TEAM, CFO):
        raise MemoryForbidden("Only the finance team can release entries.")
    if row["visibility"] == "exec" and by != CFO:
        raise MemoryForbidden("CFO-only entries cannot be released by the AP team.")
    if row["subject"] == "org":
        raise MemoryForbidden("Organization-wide entries cannot be shared with a supplier.")
    if row["visibility"] == "external":
        raise MemoryForbidden("This entry is already shared with the supplier.")
    conn.execute(
        "UPDATE memory SET visibility = 'external', released_by = ?, released_at = ? WHERE id = ?",
        (by, now_iso(), memory_id),
    )
    return dict(conn.execute("SELECT * FROM memory WHERE id = ?", (memory_id,)).fetchone())


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def _filter_query(rows: list[sqlite3.Row], query: str | None) -> list[sqlite3.Row]:
    if not query or not str(query).strip():
        return rows
    wanted = _tokens(str(query))
    if not wanted:
        return rows
    scored = [(len(wanted & _tokens(r["fact"] + " " + r["type"])), r) for r in rows]
    matched = [r for score, r in sorted(scored, key=lambda x: -x[0]) if score > 0]
    # If nothing matches, return everything rather than hiding context.
    return matched or rows


def supplier_view(row: sqlite3.Row | dict) -> dict:
    """What a supplier may see of an entry: never the author or the layer (rule 6)."""
    return {"fact": row["fact"], "type": row["type"], "date": pretty_date(row["created_at"])}


def read_for_supplier(conn: sqlite3.Connection, supplier_id: str, query: str | None = None, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM memory WHERE subject = ? AND visibility = 'external' ORDER BY created_at DESC, id DESC",
        (supplier_id,),
    ).fetchall()
    return [supplier_view(r) for r in _filter_query(rows, query)[:limit]]


def full_view(row: sqlite3.Row, supplier_names: dict[str, str]) -> dict:
    return {
        "id": row["id"],
        "subject": row["subject"],
        "supplier": "Whole organization" if row["subject"] == "org" else supplier_names.get(row["subject"], row["subject"]),
        "fact": row["fact"],
        "type": row["type"],
        "visibility": row["visibility"],
        "layer": LAYER_LABELS[row["visibility"]],
        "author": row["author"],
        "author_label": AUTHOR_LABELS.get(row["author"], row["author"]),
        "created_at": row["created_at"],
        "date": pretty_date(row["created_at"]),
        "released_by": row["released_by"],
        "released_at": row["released_at"],
    }


def read_for_role(
    conn: sqlite3.Connection,
    role: str,
    *,
    subject: str | None = None,
    query: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Read for the AP team (external + internal) or the CFO (all layers)."""
    layers = READABLE[role]
    sql = f"SELECT * FROM memory WHERE visibility IN ({','.join('?' * len(layers))})"
    params: list[Any] = list(layers)
    if subject:
        sql += " AND subject = ?"
        params.append(subject)
    sql += " ORDER BY created_at DESC, id DESC"
    rows = conn.execute(sql, params).fetchall()
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM suppliers")}
    return [full_view(r, names) for r in _filter_query(rows, query)[:limit]]
