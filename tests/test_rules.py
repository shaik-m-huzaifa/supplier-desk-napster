"""Acceptance tests for visibility rules and tool permissions (spec §11)."""

import json

import pytest

from app.args import extract_args, extract_trusted_session
from app.formatting import inr, next_weekday, rupees_in_words, today, pretty_date

from .conftest import CFO_KEY, SUP_KEY


# 1 ---------------------------------------------------------------------------
def test_wrong_phone_digits_fail_verification(asha):
    wrong_phone = asha("verify_supplier", supplier_code="SUP-014", phone_last4="2039")
    wrong_code = asha("verify_supplier", supplier_code="SUP-999", phone_last4="2038")
    assert wrong_phone["ok"] is False and wrong_code["ok"] is False
    assert wrong_phone["error"] == wrong_code["error"]  # no hint about which part was wrong


def test_portal_login_rejects_wrong_phone(client):
    assert client.post("/api/portal/login", json={"supplier_code": "SUP-014", "phone_last4": "0000"}).status_code == 401
    assert client.post("/api/portal/login", json={"supplier_code": "sup 14", "phone_last4": "2038"}).status_code == 200


# 2 ---------------------------------------------------------------------------
def test_cannot_read_another_suppliers_invoice(asha, ravi):
    other = asha("get_invoice", session_id=ravi, invoice_number="INV-9920")  # belongs to SUP-007
    missing = asha("get_invoice", session_id=ravi, invoice_number="INV-0001")
    assert other["ok"] is False and missing["ok"] is False
    assert other["error"] == missing["error"]
    own = asha("get_invoice", session_id=ravi, invoice_number="inv 4471")
    assert own["ok"] and own["result"]["status"] == "rejected"
    assert "PO-88231" in own["result"]["reason"]
    assert own["result"]["amount_spoken"] == "four lakh twenty thousand rupees"


def test_tools_require_a_session(asha):
    r = asha("list_invoices", session_id="made-up")
    assert r["ok"] is False and "verify" in r["error"]
    r = asha("list_invoices", session_id="seed-sup014-first-call")  # seeded history is not a live session
    assert r["ok"] is False


# 3 ---------------------------------------------------------------------------
def test_asha_note_visible_to_cfo_not_supplier(asha, dev, client, ravi):
    fact = "Second call about INV-4471; needs the money for wages on the 5th."
    assert asha("remember", session_id=ravi, fact=fact, type="commitment")["ok"]

    cfo_facts = [e["fact"] for e in dev("recall", subject="SUP-014")["result"]["entries"]]
    assert fact in cfo_facts

    supplier_facts = [u["fact"] for u in asha("recall", session_id=ravi)["result"]["updates"]]
    assert fact not in supplier_facts

    portal = client.get("/api/portal/state", headers={"X-Session-Id": ravi}).json()
    assert fact not in [u["fact"] for u in portal["updates"]]

    team = client.get("/api/team/memory").json()["entries"]
    entry = next(e for e in team if e["fact"] == fact)
    assert entry["layer"] == "Finance team" and entry["author"] == "asha"


# 4 ---------------------------------------------------------------------------
@pytest.mark.parametrize("visibility", ["external", "exec", "shared", "cfo"])
def test_asha_cannot_write_external_or_exec(asha, dev, ravi, visibility):
    fact = f"Attempted {visibility} write"
    r = asha("remember", session_id=ravi, fact=fact, type="decision", visibility=visibility, subject="SUP-007")
    assert r["ok"]
    entries = [e for e in dev("recall")["result"]["entries"] if e["fact"] == fact]
    assert len(entries) == 1
    assert entries[0]["visibility"] == "internal"
    assert entries[0]["subject"] == "SUP-014"  # always about the verified supplier
    assert entries[0]["type"] == "note"  # Asha can't record decisions
    assert fact not in [u["fact"] for u in asha("recall", session_id=ravi)["result"]["updates"]]


def test_asha_escalation_is_internal(asha, dev, ravi):
    r = asha("escalate_to_ap_team", session_id=ravi, summary="Ravi wants to speak to a person about INV-4471.")
    assert r["ok"] and r["result"]["reference"].startswith("ESC-")
    flagged = dev("get_supplier_briefing")["result"]["escalations_and_disputes_last_7_days"]
    assert flagged[0]["type"] == "escalation" and flagged[0]["layer"] == "Finance team"


# 5 ---------------------------------------------------------------------------
def test_cfo_priority_reaches_supplier_and_resubmission_uses_next_weekday(asha, dev, client, ravi):
    r = dev("set_payment_priority", supplier_id="SUP-014", priority=True, tell_supplier=True)
    assert r["ok"] and r["result"]["layer"] == "Shared with supplier"

    updates = asha("recall", session_id=ravi)["result"]["updates"]
    assert any("priority" in u["fact"] for u in updates)
    for u in updates:
        assert "author" not in u and "visibility" not in u and "released_by" not in u
    for u in client.get("/api/portal/state", headers={"X-Session-Id": ravi}).json()["updates"]:
        assert "author" not in u and "visibility" not in u

    r = asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-88213")
    assert r["ok"], r
    expected = pretty_date(next_weekday(today()))
    assert r["result"]["status"] == "scheduled"
    assert r["result"]["payment_date"] == expected

    # The server wrote a factual external status line.
    facts = [u["fact"] for u in asha("recall", session_id=ravi)["result"]["updates"]]
    assert f"INV-4471 resubmitted with corrected PO-88213; scheduled for payment on {expected}." in facts
    # And it left the CFO's deadline list.
    msme = dev("get_supplier_briefing")["result"]["msme_near_deadline"]
    assert "INV-4471" not in [m["invoice"] for m in msme]


def test_resubmission_without_priority_goes_to_friday(asha, ravi):
    r = asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="88213")
    assert r["ok"]
    from app.formatting import next_friday
    assert r["result"]["payment_date"] == pretty_date(next_friday(today()))
    again = asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-88213")
    assert again["ok"] is False  # no longer rejected


# 6 ---------------------------------------------------------------------------
def test_cfo_only_decision_hidden_and_not_releasable_by_team(asha, dev, client, ravi):
    r = dev("set_payment_priority", supplier_id="Shree Ganesh", priority=True, tell_supplier=False)
    assert r["ok"] and r["result"]["layer"] == "CFO only"
    decision_id = r["result"]["decision_id"]

    assert all("priority" not in u["fact"] for u in asha("recall", session_id=ravi)["result"]["updates"])
    assert decision_id not in [e["id"] for e in client.get("/api/team/memory").json()["entries"]]
    assert client.post(f"/api/team/release/{decision_id}").status_code == 403


def test_team_can_release_internal_but_not_org(asha, dev, client, ravi):
    asha("remember", session_id=ravi, fact="Will send the corrected invoice copy by email.", type="commitment")
    entry = next(e for e in client.get("/api/team/memory").json()["entries"] if "corrected invoice copy" in e["fact"])
    assert client.post(f"/api/team/release/{entry['id']}").status_code == 200
    assert "Will send the corrected invoice copy by email." in [
        u["fact"] for u in asha("recall", session_id=ravi)["result"]["updates"]]
    assert client.post(f"/api/team/release/{entry['id']}").status_code == 403  # already shared

    assert client.post("/api/team/notes", json={"subject": "org", "fact": "Month-end close on the 30th."}).status_code == 200
    org = next(e for e in client.get("/api/team/memory").json()["entries"] if e["subject"] == "org")
    assert client.post(f"/api/team/release/{org['id']}").status_code == 403

    r = dev("remember", subject="org", fact="Share our cash plan", visibility="external")
    assert r["ok"] is False


def test_team_cannot_see_exec_entries(client):
    layers = {e["visibility"] for e in client.get("/api/team/memory").json()["entries"]}
    assert "exec" not in layers


# 7 ---------------------------------------------------------------------------
def test_cannot_resubmit_with_another_suppliers_po(asha, ravi):
    r = asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-85911")  # SUP-022's
    nonexistent = asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-11111")
    assert r["ok"] is False and nonexistent["ok"] is False
    assert "not an open purchase order" in r["error"]
    # PO already used / too small also fail
    assert asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-87102")["ok"] is False
    assert asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-88540")["ok"] is False


def test_cfo_tool_on_supplier_url_fails(client, ravi):
    r = client.post(f"/fn/{SUP_KEY}/set_payment_priority",
                    json={"arguments": {"supplier_id": "SUP-014", "priority": True, "tell_supplier": True}})
    assert r.status_code == 200 and r.json()["ok"] is False
    r = client.post(f"/fn/{SUP_KEY}/get_supplier_briefing", json={})
    assert r.json()["ok"] is False


def test_unknown_role_key_returns_404(client):
    assert client.post("/fn/not-a-key/recall", json={}).status_code == 404
    assert client.post(f"/fn/{CFO_KEY}x/recall", json={}).status_code == 404


def test_trusted_metadata_session_overrides_model_session(client, ravi):
    other = client.post("/api/portal/login", json={"supplier_code": "SUP-007", "phone_last4": "5512"}).json()
    payload = {"call_id": "c1", "name": "list_invoices", "arguments": {"session_id": other["session_id"]},
               "metadata": {"external_client_profile": {"session_id": ravi}}}
    r = client.post(f"/fn/{SUP_KEY}/list_invoices", json=payload).json()
    assert r["ok"] and r["result"]["supplier"] == "Shree Ganesh Fabricators"
    # The model can't forge the trusted field via arguments.
    r = client.post(f"/fn/{SUP_KEY}/list_invoices", json={"arguments": {"_trusted_session_id": ravi}}).json()
    assert r["ok"] is False


# 8 ---------------------------------------------------------------------------
def test_briefing_ranks_inv_4471_first_with_six_days(dev):
    b = dev("get_supplier_briefing")["result"]
    top = b["msme_near_deadline"][0]
    assert top["invoice"] == "INV-4471" and top["days_left"] == 6
    assert top["supplier"] == "Shree Ganesh Fabricators"
    assert b["blocked_invoices"][0]["invoice"] == "INV-4471"
    assert "INV-3318" in [x["invoice"] for x in b["blocked_invoices"]]
    assert "Shree Ganesh Fabricators" in b["headline"]


def test_reset_restores_seed(client, asha, ravi):
    asha("resubmit_invoice", session_id=ravi, invoice_number="INV-4471", corrected_po="PO-88213")
    assert client.post("/api/admin/reset").status_code == 200
    b = client.get("/api/cfo/briefing").json()
    assert b["msme_near_deadline"][0]["invoice"] == "INV-4471"


# 9 ---------------------------------------------------------------------------
ARGS = {"session_id": "abc", "invoice_number": "INV-4471"}


@pytest.mark.parametrize("payload", [
    {"arguments": ARGS},
    {"arguments": json.dumps(ARGS)},
    {"args": ARGS},
    {"parameters": ARGS},
    {"params": ARGS},
    {"input": ARGS},
    {"data": ARGS},
    {"data": {"arguments": json.dumps(ARGS)}},
    {"name": "get_invoice", "call_id": "x", **ARGS},
    {"function": {"name": "get_invoice", "arguments": json.dumps(ARGS)}},
    {"item_id": "i1", "call_id": "c1", "name": "get_invoice", "arguments": ARGS,
     "metadata": {"external_client_id": "SUP-014", "external_client_profile": {"session_id": "trusted"}}},
    json.dumps({"arguments": ARGS}),
])
def test_argument_extractor_envelopes(payload):
    assert extract_args(payload) == ARGS


def test_trusted_session_extractor():
    assert extract_trusted_session({"metadata": {"external_client_profile": {"session_id": "s"}}}) == "s"
    assert extract_trusted_session({"metadata": {"externalClientProfile": json.dumps({"sessionId": "t"})}}) == "t"
    assert extract_trusted_session({"arguments": {"session_id": "x"}}) is None


def test_debug_endpoint_requires_admin_key(client):
    client.post(f"/fn/{CFO_KEY}/find_supplier", json={"args": {"name": "Apex"}})
    assert client.get("/api/debug/calls?key=wrong").status_code == 404
    calls = client.get("/api/debug/calls?key=test-admin").json()["calls"]
    assert calls[-1]["payload"] == {"args": {"name": "Apex"}}


def test_activity_log_redacts_session_and_phone(client, asha, ravi):
    asha("get_invoice", session_id=ravi, invoice_number="INV-4471")
    text = json.dumps(client.get("/api/team/activity").json())
    assert ravi not in text and "2038" not in text
    assert "INV-4471" in text


# Formatting -----------------------------------------------------------------
def test_indian_formatting():
    assert inr(420000) == "₹4,20,000"
    assert inr(1840000) == "₹18,40,000"
    assert inr(123456789) == "₹12,34,56,789"
    assert inr(999) == "₹999"
    assert rupees_in_words(1840000) == "eighteen lakh forty thousand rupees"
    assert rupees_in_words(96000) == "ninety-six thousand rupees"


# Pages without Napster -------------------------------------------------------
@pytest.mark.parametrize("path", ["/", "/portal", "/cfo", "/team", "/static/styles.css", "/static/common.js"])
def test_pages_load_without_napster(client, path):
    assert client.get(path).status_code == 200


def test_config_reports_agents_not_connected(client):
    cfg = client.get("/api/config").json()
    assert cfg["napster"] == {"supplier": False, "cfo": False}
    assert client.post("/api/napster/token", json={"agent": "cfo"}).status_code == 503
    assert client.get("/api/health").json() == {"ok": True}
