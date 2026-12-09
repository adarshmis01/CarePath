from fastapi.testclient import TestClient

from backend.portfolio import app


def test_public_workspace_read_only():
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok", "mode": "synthetic-read-only", "release": "cms-policy-v1"}
    cases = client.get("/api/cases").json()["cases"]
    assert len(cases) == 3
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


def test_dated_cms_snapshot_and_read_only_policy_search():
    client = TestClient(app)
    payload = client.get("/api/policies").json()
    assert payload["source"]["publisher"] == "Centers for Medicare & Medicaid Services"
    assert payload["source"]["guide_date"] == "2026-09-02"
    assert {row["code"] for row in payload["items"]} == {"K0823", "E0194", "E0277"}
    matches = client.get("/api/policies", params={"q": "air mattress"}).json()["items"]
    assert [row["code"] for row in matches] == ["E0277"]
    row, = client.get("/api/policies", params={"q": "k0823"}).json()["items"]
    assert row["nationwide_from"] == "2018-09-01"
    assert row["url"].startswith("https://www.cms.gov/") and row["url"].endswith("#page=15")
    case = client.get("/api/cases/SAMPLE-001").json()
    assert case["policy"] == row
    assert client.get("/api/policies", params={"q": "unsupported"}).json()["items"] == []
    assert client.get("/api/policies", params={"q": '"* OR random'}).json()["items"] == []
    assert client.get("/api/policies", params={"q": "a" * 81}).status_code == 422
    assert client.post("/api/policies", json={}).status_code == 405


def test_readiness_is_a_stateless_calculation_over_demo_document_ids():
    client = TestClient(app)
    path = "/api/cases/SAMPLE-001"
    initial = client.get(path).json()
    incomplete = client.post(path + "/readiness", json={"received_ids": ["request"]}).json()
    assert incomplete["missing"] == ["Face-to-face encounter note"]
    assert not incomplete["ready"] and incomplete["steps"][-1]["state"] == "Waiting for documents"
    complete = client.post(path + "/readiness", json={"received_ids": ["request", "summary"]}).json()
    assert complete["ready"] and complete["steps"][1]["state"] == "K0823"
    assert client.post(path + "/readiness", json={"received_ids": ["unknown"]}).status_code == 422
    assert client.post(path + "/readiness", json={"received_ids": [], "patient_ref": "blocked"}).status_code == 422
    assert client.post("/api/cases/PRIVATE/readiness", json={"received_ids": []}).status_code == 404
    assert client.get(path).json() == initial
