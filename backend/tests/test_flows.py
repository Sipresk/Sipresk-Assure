"""End-to-end flows through the HTTP API: the pilot scenarios."""
from conftest import H

CONNECTOR = {"X-Connector-Key": "dev-connector-sys-c"}


def finding(client, system, control):
    return next(f for f in client.get(f"/findings?system={system}", headers=H("auditor")).json() if f["control"] == control)


def apply_2025(client):
    r = client.post("/intake/sources", json={"framework": "DADM", "version": "2025", "official": "2025"}, headers=H("admin"))
    assert r.status_code == 201, r.text
    return r.json()


def test_policy_change_scenario(client):
    body = apply_2025(client)
    drafts = {d["key"]: d for d in body["drafts"]}
    assert drafts["R-GBA"]["change"] == "added" and drafts["R-GBA"]["min_level"] == 2
    assert drafts["R-CONTINGENCY"]["change"] == "retired"
    assert drafts["R-PEER"]["clause"] == "6.3.7" and drafts["R-PEER"]["min_level"] == 2
    assert [drafts[k]["min_level"] for k in ("R-NOTICE", "R-TRAIN", "R-APPROVAL", "R-HUMAN")] == [1, 1, 1, 3]
    assert "threshold" not in drafts["R-MONITOR"]["criteria"]  # the DADM sets no number; departments do

    ap = client.post(f"/intake/sources/{body['source_version_id']}/approve", json={}, headers=H("admin")).json()
    assert set(ap["impact"]["systems"]) == {"SYS-A", "SYS-B", "SYS-C"}
    ch = client.post(f"/impact/{ap['impact_run_id']}/reassess", headers=H("reviewer")).json()["changes"]
    got = {(c["system"], c["control"]): (c["from"], c["to"]) for c in ch}
    assert got[("SYS-A", "CTL-NOTICE")] == ("na", "unable")  # notice now applies at level I
    assert got[("SYS-A", "CTL-APPROVAL")] == ("na", "unable")
    assert got[("SYS-C", "CTL-CONTINGENCY")][1] == "retired"
    assert got[("SYS-C", "CTL-GBA")] == ("none", "unable")
    tickets = client.get("/tickets", headers=H("owner")).json()
    assert ("SYS-A", "open") in {(t["system"], t["status"]) for t in tickets}


def test_fix_closes_ticket_automatically(client):
    sid = apply_2025(client)["source_version_id"]
    run = client.post(f"/intake/sources/{sid}/approve", json={}, headers=H("admin")).json()["impact_run_id"]
    client.post(f"/impact/{run}/reassess", headers=H("admin"))
    r = client.post("/systems/SYS-A/evidence", headers=H("owner"), json={
        "control": "CTL-NOTICE", "title": "Portal notice", "ref": "records://sys-a/notice", "languages": ["en", "fr"],
        "excerpt": "Notice: an automated system sorts your ticket; this decision can be changed by staff."})
    assert r.status_code == 201
    assert finding(client, "SYS-A", "CTL-NOTICE")["state"] == "met"
    t = next(t for t in client.get("/tickets", headers=H("owner")).json()
             if t["system"] == "SYS-A" and t["title"].startswith("CTL-NOTICE"))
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
    goc = {s["key"] for s in client.get("/systems", headers=H("goc-auditor")).json()}
    assert "SYS-CBSA-CRES" in goc and not goc & {"SYS-A", "SYS-B", "SYS-C"}
    assert client.get("/systems/SYS-C", headers=H("goc-auditor")).status_code == 404
    assert client.get("/systems/SYS-CBSA-CRES", headers=H("owner")).status_code == 404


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
    assert {r["platform_system_id"] for r in ex["records"]} == {"SYS-A", "SYS-B", "SYS-C"}
    assert {"ai_register_id", "name_ai_system_en", "involves_personal_information"} <= set(ex["fields"])
    g = client.get("/graph?evidence=true", headers=H("owner")).json()
    kinds = {n["kind"] for n in g["nodes"]}
    assert kinds == {"framework", "requirement", "control", "system", "evidence"}
    assert any(e.get("state") for e in g["edges"])


def test_fairness_threshold_is_a_department_parameter(client):
    p = client.get("/parameters", headers=H("auditor")).json()["items"]
    assert [(x["key"], x["value"]) for x in p] == [("fairness.min_ratio", 0.8)] and "29 CFR 1607.4(D)" in p[0]["source"]
    f = finding(client, "SYS-C", "CTL-BIAS")
    assert f["state"] == "met" and "department parameter" in f["metric"]["threshold_source"]
    assert client.post("/parameters", headers=H("reviewer"), json={"key": "fairness.min_ratio", "value": 0.9,
                       "source": "x"}).status_code == 403
    assert client.post("/parameters", headers=H("approver"), json={"key": "fairness.min_ratio", "value": 0.9,
                       "source": ""}).status_code == 422
    r = client.post("/parameters", headers=H("approver"), json={"key": "fairness.min_ratio", "value": 0.9,
                    "source": "SSC decision record 2026-12 (test)"})
    assert r.status_code == 201
    assert finding(client, "SYS-C", "CTL-BIAS")["state"] == "notmet"  # W06 value 0.84 is under 0.90
    hist = client.get("/parameters?include_retired=true", headers=H("auditor")).json()["items"]
    assert [x["status"] for x in hist] == ["retired", "active"]


def test_overdue_ticket_is_escalated(client):
    client.post("/ingest/SYS-C/metrics", headers=CONNECTOR, json={
        "kind": "fair", "name": "disparate_impact_ratio", "period": "W07", "value": 0.71})
    t = next(t for t in client.get("/tickets", headers=H("owner")).json() if t["status"] == "open")
    from datetime import datetime, timedelta
    late = (datetime.fromisoformat(t["due"]) + timedelta(days=1)).isoformat()
    out = client.post("/tickets/escalate", headers=H("admin"), json={"now": late}).json()
    assert any(x["key"] == t["key"] and x["escalation_level"] == 1 for x in out)
    # not overdue any more: a second run right away does nothing
    assert client.post("/tickets/escalate", headers=H("admin"), json={"now": late}).json() == []
    assert client.post("/tickets/escalate", headers=H("owner"), json={}).status_code == 403
