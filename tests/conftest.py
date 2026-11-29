import os

os.environ["SUPPLIER_DESK_NO_AUTOAPP"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

SUP_KEY = "test-supplier-key"
CFO_KEY = "test-cfo-key"


@pytest.fixture
def client(tmp_path):
    settings = Settings(db_path=str(tmp_path / "test.sqlite"), fn_key_supplier=SUP_KEY, fn_key_cfo=CFO_KEY,
                        admin_key="test-admin")
    with TestClient(create_app(settings)) as c:
        yield c


def call(client, role, tool, **args):
    key = SUP_KEY if role == "supplier" else CFO_KEY
    r = client.post(f"/fn/{key}/{tool}", json={"arguments": args})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def asha(client):
    def _call(tool, **args):
        return call(client, "supplier", tool, **args)
    return _call


@pytest.fixture
def dev(client):
    def _call(tool, **args):
        return call(client, "cfo", tool, **args)
    return _call


@pytest.fixture
def ravi(asha):
    """A verified session for the hero supplier."""
    r = asha("verify_supplier", supplier_code="SUP-014", phone_last4="2038")
    assert r["ok"], r
    return r["result"]["session_id"]
