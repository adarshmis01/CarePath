from fastapi.testclient import TestClient

from backend.portfolio import app


def test_public_workspace_read_only():
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok", "mode": "synthetic-read-only"}
    cases = client.get("/api/cases").json()["cases"]
    assert len(cases) == 2
    assert all(row["id"].startswith("SAMPLE-") and "patient_ref" not in row for row in cases)
    assert cases[0]["missing"] == 1
    detail = client.get("/api/cases/" + cases[0]["id"]).json()
    assert detail["reference"]["url"].startswith("https://www.cms.gov/")
    assert sum(not item["received"] for item in detail["documents"]) == 1
    assert client.get("/api/cases/PRIVATE").status_code == 404
    assert client.post("/api/cases", json={"patient_ref": "not accepted"}).status_code == 405
    assert client.patch("/api/cases/" + cases[0]["id"], json={}).status_code == 405
    assert client.get("/api/settings").status_code == 404
    assert client.get("/api/cases/" + cases[0]["id"]).json() == detail
