"""Stateless CarePath demo with synthetic records only."""
import json
import re
import sqlite3
from threading import Lock
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="CarePath portfolio", docs_url=None, redoc_url=None, openapi_url=None)

POLICY = json.loads(Path(__file__).with_name("cms_policy_snapshot.json").read_text(encoding="utf-8"))
ENTRIES = {row["code"]: row for row in POLICY["entries"]}
META = {key: value for key, value in POLICY.items() if key != "entries"}


def policy_index():
    index = sqlite3.connect(":memory:", check_same_thread=False)
    index.execute("CREATE VIRTUAL TABLE policies USING fts5(code, title, category, summary, keywords, tokenize='porter unicode61')")
    index.executemany(
        "INSERT INTO policies VALUES (?, ?, ?, ?, ?)",
        [(r["code"], r["title"], r["category"], r["summary"], r["keywords"]) for r in ENTRIES.values()],
    )
    index.commit()
    index.execute("PRAGMA query_only=ON")
    return index


# Build once from the small checked-in snapshot. Normal requests only query it.
POLICY_INDEX = policy_index()
POLICY_LOCK = Lock()


CASES = (
    {"id": "SAMPLE-001", "service": "Equipment order intake", "owner": "Intake team",
     "status": "Needs documentation", "policy_code": "K0823",
     "reference": {
         "title": "CMS: DMEPOS order requirements",
         "url": "https://www.cms.gov/data-research/monitoring-programs/medicare-fee-service-compliance-programs/medical-review-and-education/dmepos-order-requirements",
     },
     "documents": [
         {"id": "request", "name": "Written order before delivery", "received": True},
         {"id": "summary", "name": "Face-to-face encounter note", "received": False},
     ]},
    {"id": "SAMPLE-002", "service": "Therapy authorization", "owner": "Review team",
     "status": "Ready for review", "documents": [
         {"id": "request", "name": "Service request", "received": True},
         {"id": "checklist", "name": "Completed checklist", "received": True},
     ]},
    {"id": "SAMPLE-003", "service": "Pressure-reducing mattress intake", "owner": "Equipment team",
     "status": "Needs documentation", "policy_code": "E0277", "documents": [
         {"id": "request", "name": "Standard written order", "received": True},
         {"id": "summary", "name": "Supporting medical-record summary", "received": False},
     ]},
)


@app.get("/api/policies")
def policies(q: str = Query(default="", max_length=80)):
    words = list(dict.fromkeys(re.findall(r"[a-zA-Z0-9]+", q.lower())))[:8]
    if not q.strip():
        return {"source": META, "items": list(ENTRIES.values())}
    if not words:
        return {"source": META, "items": []}
    phrase = " AND ".join(f'"{word}"' for word in words)
    with POLICY_LOCK:
        matches = POLICY_INDEX.execute(
            "SELECT code FROM policies WHERE policies MATCH ? ORDER BY bm25(policies, 6, 3, 2, 1, 1), code",
            (phrase,),
        ).fetchall()
    return {"source": META, "items": [ENTRIES[code] for code, in matches]}


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    received_ids: list[str] = Field(max_length=10)


@app.post("/api/cases/{case_id}/readiness")
def readiness(case_id: str, payload: ReviewInput):
    case = detail(case_id)
    bundle = {item["id"]: item["name"] for item in case["documents"]}
    received = set(payload.received_ids)
    if not received.issubset(bundle):
        raise HTTPException(status_code=422, detail="Only this sample case's document IDs are accepted")
    missing = [name for key, name in bundle.items() if key not in received]
    policy_code = case.get("policy_code")
    return {
        "case_id": case_id, "missing": missing, "ready": not missing,
        "outcome": "Needs documentation" if missing else "Ready for human review",
        "steps": [
            {"name": "Load sample case", "state": "Complete"},
            {"name": "Link public policy", "state": policy_code or "No linked reference"},
            {"name": "Check supporting records", "state": f"{len(missing)} missing" if missing else "Complete"},
            {"name": "Route for human review", "state": "Waiting for documents" if missing else "Ready"},
        ],
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "synthetic-read-only", "release": "cms-policy-v1"}


@app.get("/api/cases")
def worklist():
    return {"cases": [
        {k: v for k, v in case.items() if k not in {"documents", "reference"}} |
        {"missing": sum(not item["received"] for item in case["documents"])}
        for case in CASES
    ]}


@app.get("/api/cases/{case_id}")
def detail(case_id: str):
    for case in CASES:
        if case["id"] == case_id:
            return {**case, "policy": ENTRIES.get(case.get("policy_code"))}
    raise HTTPException(status_code=404, detail="Sample case not found")


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if DIST.is_dir() and (DIST / "index.html").is_file():
    @app.get("/", include_in_schema=False)
    def portfolio():
        return FileResponse(DIST / "index.html")

    @app.get("/case-study.html", include_in_schema=False)
    def case_study():
        return FileResponse(DIST / "case-study.html")

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
