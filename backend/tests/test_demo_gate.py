"""The public demo opens read-only; a write role needs the demo password (dev auth mode only)."""
import pytest

from app.config import get_settings

from .conftest import H

PW = "test-demo-password"


@pytest.fixture()
def gated(client):
    """Turn the gate on for one test, then put the settings back."""
    s = get_settings()
    before = (s.demo_write_password, s.demo_readonly_role, s.demo_contact_email)
    s.demo_write_password, s.demo_readonly_role, s.demo_contact_email = PW, "auditor", "info@sipresk.ca"
    yield client
    s.demo_write_password, s.demo_readonly_role, s.demo_contact_email = before


def test_off_by_default(client):
    """With no password set, every demo role works as before."""
    assert client.get("/me", headers=H("owner")).status_code == 200
    assert client.get("/health").json()["demo_gate"] is False


def test_readonly_role_needs_no_password(gated):
    assert gated.get("/me", headers=H("auditor")).status_code == 200
    assert gated.get("/systems", headers=H("auditor")).status_code == 200
    # the other seeded auditor is in the real-GC tenant and is also open
    assert gated.get("/me", headers=H("goc-auditor")).status_code == 200


def test_health_advertises_the_gate(gated):
    h = gated.get("/health").json()
    assert h["demo_gate"] is True
    assert h["demo_readonly_role"] == "auditor"
    assert h["demo_contact"] == "info@sipresk.ca"


@pytest.mark.parametrize("user", ["owner", "reviewer", "admin", "approver", "platform"])
def test_write_roles_are_refused_without_the_password(gated, user):
    r = gated.get("/me", headers=H(user))
    assert r.status_code == 401
    assert "info@sipresk.ca" in r.json()["detail"]


def test_wrong_password_is_refused(gated):
    assert gated.get("/me", headers={**H("owner"), "X-Demo-Password": "wrong"}).status_code == 401


def test_correct_password_allows_the_role(gated):
    assert gated.get("/me", headers={**H("owner"), "X-Demo-Password": PW}).status_code == 200


def test_the_gate_also_covers_writes(gated):
    """The point of checking in get_user: a POST cannot skip the interface and write anyway."""
    body = {"name": "Gate test", "aia": {"aia_id": "AIA-GATE", "impact_level": 1}}
    assert gated.post("/systems", json=body, headers=H("owner")).status_code == 401
    ok = gated.post("/systems", json=body, headers={**H("owner"), "X-Demo-Password": PW})
    assert ok.status_code == 201


def test_role_permissions_still_apply_to_an_open_role(gated):
    """Being open is not being allowed: the auditor still cannot write."""
    body = {"name": "Auditor attempt", "aia": {"aia_id": "AIA-RO", "impact_level": 1}}
    assert gated.post("/systems", json=body, headers=H("auditor")).status_code == 403


def test_unlock_endpoint(gated):
    assert gated.post("/demo-unlock", json={"password": PW}).json()["ok"] is True
    r = gated.post("/demo-unlock", json={"password": "nope"})
    assert r.status_code == 401
    assert "info@sipresk.ca" in r.json()["detail"]
