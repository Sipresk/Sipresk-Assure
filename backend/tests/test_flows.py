"""End-to-end flows through the HTTP API: the pilot scenarios."""
from pathlib import Path

from conftest import H

SEED = Path(__file__).resolve().parent.parent / "seed"
CONNECTOR = {"X-Connector-Key": "dev-connector-sys-c"}


def finding(client, system, control):
    return next(f for f in client.get(f"/findings?system={system}", headers=H("auditor")).json() if f["control"] == control)


def test_policy_change_scenario(client):
    text = (SEED / "policies" / "dadm_v3.md").read_text()
    r = client.post("/intake/sources", json={"framework": "DADM", "version": "v3", "text": text}, headers=H("admin"))
    assert r.status_code == 201, r.text
    body = r.json()
    drafts = {d["key"]: d for d in body["drafts"]}
    assert set(drafts) == {"R-NOTICE", "R-PEER", "R-BIAS", "R-TRAIN", "R-GENAI"}
    assert drafts["R-NOTICE"]["criteria"]["languages"] == ["en", "fr"]
    assert drafts["R-PEER"]["min_level"] == 2
    assert drafts["R-BIAS"]["criteria"]["threshold"] == 0.85
    assert drafts["R-GENAI"]["genai_only"] is True
    assert drafts["R-TRAIN"]["change"] == "retired"

    ap = client.post(f"/intake/sources/{body['source_version_id']}/approve", json={}, headers=H("admin")).json()
    rep = ap["impact"]
    assert set(rep["systems"]) == {"SYS-B", "SYS-C", "SYS-D"}  # SYS-A is level I and not generative: untouched
    ch = client.post(f"/impact/{ap['impact_run_id']}/reassess", headers=H("reviewer")).json()["changes"]
    got = {(c["system"], c["control"]): (c["from"], c["to"]) for c in ch}
    assert got[("SYS-C", "CTL-NOTICE")] == ("met", "partial")
    assert got[("SYS-D", "CTL-BIAS")] == ("met", "notmet")
    assert got[("SYS-B", "CTL-PEER")] == ("na", "unable")
    assert got[("SYS-C", "CTL-TRAIN")][1] == "retired"
    tickets = client.get("/tickets", headers=H("owner")).json()
    assert {(t["system"], t["status"]) for t in tickets} >= {("SYS-C", "open"), ("SYS-D", "open"), ("SYS-B", "open")}


def test_fix_closes_ticket_automatically(client):
    text = (SEED / "policies" / "dadm_v3.md").read_text()
    sid = client.post("/intake/sources", json={"framework": "DADM", "version": "v3", "text": text}, headers=H("admin")).json()["source_version_id"]
    run = client.post(f"/intake/sources/{sid}/approve", json={}, headers=H("admin")).json()["impact_run_id"]
    client.post(f"/impact/{run}/reassess", headers=H("admin"))
    r = client.post("/systems/SYS-C/evidence", headers=H("owner"), json={
        "control": "CTL-NOTICE", "title": "French notice", "ref": "records://sys-c/notice-fr", "languages": ["fr"],
        "excerpt": "Avis : a notice that an automated system helps with the decision is shown in French."})
    assert r.status_code == 201
    assert finding(client, "SYS-C", "CTL-NOTICE")["state"] == "met"
    t = [t for t in client.get("/tickets", headers=H("owner")).json() if t["system"] == "SYS-C"][0]
    assert t["status"] == "closed"


def test_fairness_breach_opens_ticket_and_resolve_reopens(client):
    r = client.post("/ingest/SYS-C/metrics", headers=CONNECTOR, json={
        "kind": "fair", "name": "disparate_impact_ratio", "period": "W07", "value": 0.71, "model_version": "1.4.2"})
    assert r.json()["breach"] is True
    f = finding(client, "SYS-C", "CTL-BIAS")
    assert f["state"] == "notmet" and f["metric"]["value"] == 0.71
    t = next(t for t in client.get("/tickets", headers=H("owner")).json() if t["finding"] == f["key"])
    assert t["severity"] == "High" and t["status"] == "open"
    # owner says it is fixed, but the metric still fails: ticket re-opens
    out = client.post(f"/tickets/{t['key']}/resolve", headers=H("owner")).json()
    assert out["status"] == "open"
    # better metric arrives: ticket closes by itself
    client.post("/ingest/SYS-C/metrics", headers=CONNECTOR, json={"kind": "fair", "name": "disparate_impact_ratio",
                                                                  "period": "W10", "value": 0.86})
    t = next(x for x in client.get("/tickets", headers=H("owner")).json() if x["key"] == t["key"])
    assert t["status"] == "closed"


def test_exception_puts_ticket_on_hold(client):
    client.post("/ingest/SYS-C/metrics", headers=CONNECTOR, json={"kind": "fair", "name": "dir", "period": "W07", "value": 0.7})
    f = finding(client, "SYS-C", "CTL-BIAS")
    r = client.post(f"/findings/{f['key']}/exception", headers=H("reviewer"), json={"days": 14, "condition": "All outputs reviewed by an officer"})
    assert r.status_code == 200
    t = next(x for x in client.get("/tickets", headers=H("owner")).json() if x["finding"] == f["key"])
    assert t["status"] == "on_hold"


def test_review_and_rbac(client):
    q = client.get("/review/queue", headers=H("reviewer")).json()
    low = next(f for f in q if f["confidence"] < 0.6)
    assert client.post(f"/findings/{low['key']}/decision", headers=H("owner"), json={"to_state": "met"}).status_code == 403
    r = client.post(f"/findings/{low['key']}/decision", headers=H("reviewer"), json={"to_state": "partial", "note": "Needs dates"})
    assert r.status_code == 200 and r.json()["state"] == "partial" and r.json()["reviewed"]
    tr = client.get(f"/findings/{low['key']}/trace", headers=H("auditor")).json()
    assert tr["decisions"][0]["to"] == "partial"
    assert client.post("/intake/sources", headers=H("owner"), json={"framework": "DADM", "version": "x", "text": "1 a"}).status_code == 403


def test_privacy_guard_applied_to_evidence(client):
    q = client.get("/review/queue", headers=H("reviewer")).json()
    train = next(f for f in q if f["system"] == "SYS-B" and f["control"] == "CTL-TRAIN")
    assert train["state"] == "unable" and train["confidence"] < 0.6
    p = client.post("/privacy/preview", headers=H("admin"), json={"text": "Contact Mr. Jean Roy (jean.roy@example.gc.ca, 613-555-0199)"}).json()
    assert "Jean Roy" not in p["sanitized"] and "613" not in p["sanitized"] and p["counts"]["EMAIL"] == 1


def test_tenant_isolation(client):
    assert [s["key"] for s in client.get("/systems", headers=H("owner2")).json()] == ["SYS-X"]
    assert client.get("/systems/SYS-C", headers=H("owner2")).status_code == 404
    assert client.get("/systems/SYS-X", headers=H("owner")).status_code == 404


def test_audit_chain_and_tamper(client):
    assert client.get("/audit/verify", headers=H("auditor")).json()["intact"] is True
    from sqlalchemy import update

    from app.db import new_session
    from app.models import AuditEntry
    s = new_session()
    s.execute(update(AuditEntry).where(AuditEntry.seq == 1).values(detail="edited"))
    s.commit()
    out = client.get("/audit/verify", headers=H("auditor")).json()
    assert out["intact"] is False and out["broken_at"] == 1


def test_register_new_system_from_aia(client):
    r = client.post("/systems", headers=H("owner"), json={
        "name": "Document intake triage", "owner": "Program team", "intent": "Route documents", "status": "Design",
        "funding": "Pending", "client": "External (public)", "aia": {"aia_id": "AIA-2026-022", "impact_level": "III"}})
    assert r.status_code == 201, r.text
    key = r.json()["system"]
    s = client.get(f"/systems/{key}", headers=H("owner")).json()
    assert s["impact_level"] == 3 and s["group"] == "Client-facing decision support"
    assert s["counts"]["unable"] > 0  # evidence requested
    bad = client.post("/systems", headers=H("owner"), json={"name": "x", "aia": {"impact_level": 9}})
    assert bad.status_code == 422


def test_register_export_and_graph(client):
    ex = client.get("/register/export", headers=H("owner")).json()
    assert {r["system_id"] for r in ex["records"]} == {"SYS-A", "SYS-B", "SYS-C", "SYS-D"}
    g = client.get("/graph?evidence=true", headers=H("owner")).json()
    kinds = {n["kind"] for n in g["nodes"]}
    assert kinds == {"framework", "requirement", "control", "system", "evidence"}
    assert any(e.get("state") for e in g["edges"])
