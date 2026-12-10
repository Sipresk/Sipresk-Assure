from fastapi.testclient import TestClient


def test_site_serves_api_under_prefix(client):  # the client fixture seeds the demo data
    from app.serve import site
    c = TestClient(site)
    assert c.get("/api/me", headers={"X-User": "admin"}).json()["role"] == "admin"
