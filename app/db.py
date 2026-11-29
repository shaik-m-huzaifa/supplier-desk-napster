"""SQLite schema, connections and demo seed data.

All dates are generated relative to today so the demo story always lines up.
"""

from __future__ import annotations

import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from typing import Iterator

from .formatting import iso_days_ago, next_friday, today

INVOICE_STATUSES = ("received", "approved", "scheduled", "paid", "rejected", "on_hold")
MEMORY_TYPES = ("note", "dispute", "commitment", "decision", "preference", "escalation")
VISIBILITIES = ("external", "internal", "exec")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT,
    msme INTEGER NOT NULL DEFAULT 0,
    contact TEXT,
    phone_last4 TEXT NOT NULL,
    language TEXT,
    priority INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS purchase_orders (
    number TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(id),
    amount INTEGER NOT NULL,
    description TEXT
);
CREATE TABLE IF NOT EXISTS invoices (
    number TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(id),
    po_on_invoice TEXT,
    amount INTEGER NOT NULL,
    invoice_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN {INVOICE_STATUSES}),
    reason TEXT,
    payment_date TEXT
);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    fact TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN {MEMORY_TYPES}),
    visibility TEXT NOT NULL CHECK (visibility IN {VISIBILITIES}),
    author TEXT NOT NULL,
    created_at TEXT NOT NULL,
    released_by TEXT,
    released_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(id),
    channel TEXT NOT NULL CHECK (channel IN ('portal', 'voice')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    agent TEXT NOT NULL,
    tool TEXT NOT NULL,
    detail TEXT,
    ok INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_supplier ON invoices(supplier_id);
CREATE INDEX IF NOT EXISTS idx_memory_subject ON memory(subject);
CREATE INDEX IF NOT EXISTS idx_sessions_supplier ON sessions(supplier_id);
"""


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def session_scope(db_path: str) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str, *, force_reseed: bool = False) -> None:
    """Create the schema; seed if empty, if forced, or if seeded on an earlier day."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with session_scope(db_path) as conn:
        conn.executescript(SCHEMA)
        row = conn.execute("SELECT value FROM meta WHERE key = 'seed_date'").fetchone()
        if force_reseed or row is None or row["value"] != today().isoformat():
            seed(conn)


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

HERO = ("SUP-014", "Shree Ganesh Fabricators", "Bengaluru (Peenya)", 1, "Ravi Kumar", "2038", "Hindi, Kannada")
SUPPORTING = [
    ("SUP-007", "Nandi Packaging", "Hosur", 1, "Lakshmi Narayanan", "5512", "Tamil, English"),
    ("SUP-022", "Apex Steel Distributors", "Chennai", 0, "Arvind Subramanian", "7740", "English, Tamil"),
]

BACKGROUND = [
    ("Sri Venkateshwara Castings", "Bengaluru (Bommasandra)", "Kannada, English"),
    ("Deccan Rubber Components", "Hubballi", "Kannada, Hindi"),
    ("Coromandel Fasteners", "Chennai (Ambattur)", "Tamil, English"),
    ("Mysore Precision Tools", "Mysuru", "Kannada, English"),
    ("Hosur Auto Electricals", "Hosur", "Tamil, Kannada"),
    ("Pune Forgings & Pressings", "Pune (Chakan)", "Hindi, English"),
    ("Vijaya Wiring Harness", "Bengaluru (Jigani)", "Kannada, Telugu"),
    ("Kaveri Polymers", "Mandya", "Kannada"),
    ("Annapurna Paints & Coatings", "Coimbatore", "Tamil, English"),
    ("Malnad Logistics", "Shivamogga", "Kannada, English"),
    ("Sahyadri Gaskets", "Belagavi", "Kannada, Marathi"),
    ("Tirupur Textiles Industrial", "Tiruppur", "Tamil"),
    ("Bharat Bearings Agency", "Bengaluru (Rajajinagar)", "Hindi, English"),
    ("Nilgiri Glass Works", "Coimbatore", "Tamil, English"),
    ("Krishna Machining Works", "Bengaluru (Peenya)", "Kannada, Telugu"),
    ("Ganga Industrial Supplies", "Chennai (Guindy)", "Hindi, Tamil"),
    ("Udupi Engineering Services", "Udupi", "Kannada, Tulu"),
]
CONTACTS = [
    "Suresh Gowda", "Priya Iyer", "Mohammed Irfan", "Kavya Shetty", "Rajesh Pillai", "Anita Deshpande",
    "Venkat Reddy", "Shalini Rao", "Karthik Murugan", "Deepa Hegde", "Imran Khan", "Meena Krishnan",
    "Naveen Patil", "Farah Sheikh", "Gopal Nair", "Sunita Joshi", "Harish Bhat",
]
ITEMS = [
    "Machined brackets", "Rubber bushes", "Fastener kits", "Wiring harness sets", "Paint and primer",
    "Gaskets and seals", "Bearings", "Castings", "Packaging crates", "Freight services", "Tooling repairs",
]


def _d(days_ago: int) -> str:
    return (today() - timedelta(days=days_ago)).isoformat()


def seed(conn: sqlite3.Connection) -> None:
    for table in ("activity", "sessions", "memory", "invoices", "purchase_orders", "suppliers", "meta"):
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('memory', 'activity')")

    sup = "INSERT INTO suppliers (id, name, city, msme, contact, phone_last4, language) VALUES (?,?,?,?,?,?,?)"
    po = "INSERT INTO purchase_orders (number, supplier_id, amount, description) VALUES (?,?,?,?)"
    inv = (
        "INSERT INTO invoices (number, supplier_id, po_on_invoice, amount, invoice_date, status, reason, payment_date)"
        " VALUES (?,?,?,?,?,?,?,?)"
    )
    t = today()

    # Hero supplier: the demo story depends on these exact values.
    conn.execute(sup, HERO)
    conn.executemany(po, [
        ("PO-88213", "SUP-014", 420000, "Fabricated chassis brackets, batch 7"),
        ("PO-87102", "SUP-014", 185000, "Welded seat frames"),
        ("PO-88540", "SUP-014", 96000, "Sheet-metal heat shields"),
    ])
    conn.executemany(inv, [
        ("INV-4471", "SUP-014", "PO-88231", 420000, _d(39), "rejected",
         "The PO number on the invoice (PO-88231) does not match an open purchase order.", None),
        ("INV-4302", "SUP-014", "PO-87102", 185000, _d(55), "paid", None, _d(20)),
        ("INV-4519", "SUP-014", "PO-88540", 96000, _d(12), "scheduled", None, (t + timedelta(days=6)).isoformat()),
    ])

    # Supporting suppliers.
    for row in SUPPORTING:
        conn.execute(sup, row)
    conn.execute(po, ("PO-86650", "SUP-007", 138000, "Corrugated export cartons"))
    conn.execute(inv, ("INV-9920", "SUP-007", "PO-86650", 138000, _d(36), "approved", None, None))
    conn.execute(po, ("PO-85911", "SUP-022", 1840000, "Cold-rolled steel coils"))
    conn.execute(inv, ("INV-3318", "SUP-022", "PO-85911", 1840000, _d(33), "on_hold",
                       "Quantity variance: billed quantity is 4% above goods received.", None))

    # Background suppliers: unpaid invoices are always under 30 days old so the
    # hero supplier tops the CFO briefing.
    rng = random.Random(4471)
    po_no, inv_no = 70100, 5000
    for i, (name, city, lang) in enumerate(BACKGROUND):
        sid = f"SUP-{101 + i:03d}"
        conn.execute(sup, (sid, name, city, int(rng.random() < 0.55), CONTACTS[i], f"{rng.randint(0, 9999):04d}", lang))
        for _ in range(rng.randint(3, 6)):
            po_no += rng.randint(3, 40)
            inv_no += rng.randint(2, 30)
            amount = rng.randrange(18000, 900000, 500)
            conn.execute(po, (f"PO-{po_no}", sid, amount, rng.choice(ITEMS)))
            if rng.random() < 0.5:
                age = rng.randint(32, 120)
                conn.execute(inv, (f"INV-{inv_no}", sid, f"PO-{po_no}", amount, _d(age), "paid", None,
                                   _d(max(1, age - rng.randint(20, 44)))))
            else:
                age = rng.randint(1, 27)
                status = rng.choices(["received", "approved", "scheduled", "on_hold"], [3, 3, 3, 1])[0]
                reason = "Awaiting goods receipt confirmation from stores." if status == "on_hold" else None
                pay = next_friday(t).isoformat() if status == "scheduled" else None
                conn.execute(inv, (f"INV-{inv_no}", sid, f"PO-{po_no}", amount, _d(age), status, reason, pay))

    # Starting org memory.
    mem = "INSERT INTO memory (subject, fact, type, visibility, author, created_at) VALUES (?,?,?,?,?,?)"
    conn.executemany(mem, [
        ("SUP-007", "Asked about early payment on INV-9920; told it goes in the standard payment run.",
         "note", "internal", "asha", iso_days_ago(3)),
        ("SUP-022", "Quantity variance of 4% on INV-3318. Hold until the goods receipt is corrected.",
         "note", "internal", "ap_team", iso_days_ago(2)),
        ("org", "Pay MSME suppliers ahead of large distributors this month; cash is tight until the 15th.",
         "decision", "exec", "cfo", iso_days_ago(4)),
    ])

    # Earlier supplier conversations (expired sessions) so contact counts look real.
    ses = "INSERT INTO sessions (token, supplier_id, channel, created_at) VALUES (?,?,?,?)"
    conn.executemany(ses, [
        ("seed-sup014-first-call", "SUP-014", "voice", iso_days_ago(5)),
        ("seed-sup007-call", "SUP-007", "portal", iso_days_ago(3)),
        ("seed-sup022-call", "SUP-022", "voice", iso_days_ago(2)),
    ])

    conn.execute("INSERT INTO meta (key, value) VALUES ('seed_date', ?)", (t.isoformat(),))
