"""Stateless CarePath demo with synthetic records only."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="CarePath portfolio", docs_url=None, redoc_url=None, openapi_url=None)

CASES = (
    {"id": "SAMPLE-001", "service": "Equipment order intake", "owner": "Intake team",
     "status": "Needs documentation",
     "reference": {
         "title": "CMS: DMEPOS order requirements",
         "url": "https://www.cms.gov/data-research/monitoring-programs/medicare-fee-service-compliance-programs/medical-review-and-education/dmepos-order-requirements",
     },
     "documents": [
         {"id": "request", "name": "Illustrative order form", "received": True},
         {"id": "summary", "name": "Supporting summary", "received": False},
     ]},
    {"id": "SAMPLE-002", "service": "Therapy authorization", "owner": "Review team",
     "status": "Ready for review", "documents": [
         {"id": "request", "name": "Service request", "received": True},
         {"id": "checklist", "name": "Completed checklist", "received": True},
     ]},
)


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "synthetic-read-only"}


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
            return case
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
