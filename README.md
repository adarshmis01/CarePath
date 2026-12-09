# CarePath

> **Portfolio prototype.** Use synthetic workspace records only. CarePath does not send payer requests and is not approved for real patient data.

[Read the portfolio case study](CASE_STUDY.md) for the problem, the demo walkthrough, and what this prototype has verified.

CarePath is a provider-side authorization coordination workspace for organizing case intake, supporting-record readiness, coordinator follow-up, payer responses, policy references, and review history.

It keeps case operations in a versioned SQLite database, stores curated policy passages in ChromaDB, and uses a deterministic LangGraph workflow to prepare a checklist packet for human review. The React interface includes an operational overview, authorization worklist, case workspace, policy library, workflow history, audit history, connection status, and an About walkthrough. Primary navigation stays in the top header and collapses into a menu on smaller screens.

## Current capabilities

- Search and filter cases; create and update case status, urgency, ownership, and target dates.
- Register supporting-record metadata and checklist state; add coordinator notes and assigned follow-up tasks.
- Record outbound submission events through an existing approved channel and payer responses; CarePath never sends either request.
- View dashboard metrics calculated from persisted workspace cases and response history. Missing measurements remain unavailable rather than estimated.
- Search source-attributed CMS, HL7 Da Vinci, AHRQ, and HHS references in ChromaDB.
- Run a deterministic document-readiness workflow, inspect its steps and references, and record a human review event.
- Export a generic FHIR R4 collection Bundle for local review. This is not a Da Vinci PAS request and is not sent to a payer.
- Review append-only audit events and workspace integration status.
- Switch between light and dark appearance.

## Public portfolio deployment

The free Render blueprint serves a separate, read-only public mode from one web service. It uses synthetic cases and the walkthrough keeps checklist changes in memory in the browser. It ships an attributed, dated CMS policy snapshot with three selected Medicare fee-for-service DMEPOS codes. Look up a code or equipment term using SQLite FTS5, then see source pages and the nationwide implementation date. The snapshot is curated, not an exhaustive or live rules feed. A stateless API calculates readiness from synthetic checklist IDs; no user data is written. The deployment does not load existing databases and has no payer, EHR, or paid API dependency.

The Docker image builds the UI with the public mode enabled and serves it from the isolated FastAPI app. Render checks /api/health and rebuilds on pushes to main. The free web service may sleep after inactivity.

## Local setup

Requirements: Python 3.14+, `uv`, and Node.js with npm.

```powershell
# From the repository root
uv sync
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8003
```

In another terminal:

```powershell
# From the repository root in a second terminal
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5176>. The frontend proxies `/api` to `http://127.0.0.1:8003` during development. Set `CAREPATH_API_TARGET` before starting Vite to use another API host, or set `VITE_API_BASE` at build time when the deployed frontend should call a configured API origin directly. The API documentation is available at <http://localhost:8003/docs>.

`CAREPATH_DB`, `CAREPATH_RUNS_DB`, and `CAREPATH_CHROMA_DIR` can point to separate storage locations for isolated runs or alternate installs. `CAREPATH_API_TARGET` configures the Vite development proxy. `VITE_API_BASE` configures a built frontend API origin. `CAREPATH_ADMIN_TOKEN` enables bearer-token protection for `/api/*` except health. `CAREPATH_ENV=production` requires that token. `CAREPATH_CORS_ORIGINS` is a comma-separated list of allowed frontend origins. Do not expose the development server directly to the public internet.

## Storage and data

- `data/carepath.sqlite3`: cases, checklist metadata, notes, tasks, payer submissions and responses, workflow records, and audit events.
- `data/runs.sqlite`: LangGraph workflow checkpoints. Workflow state is limited to a generic service category and normalized checklist categories; patient references, diagnoses, notes, and raw document labels are excluded.
- `data/chroma/`: persistent ChromaDB policy collection and source metadata.

On startup, the app creates or migrates its SQLite schema and preserves recognized legacy audit and workflow rows. Three preloaded workspace records support first-run evaluation and are excluded from response-time measurements. Metrics and charts use persisted records only.

The document register stores metadata and status, not document files. A local identifier mask is not de-identification. Do not enter real patient information in this local installation.

## API surface

- `GET /api/health`, `GET /api/metrics`
- `GET|POST /api/cases`, `GET|PATCH /api/cases/{case_id}`
- `POST /api/cases/{case_id}/documents`, `PATCH /api/documents/{document_id}`
- `POST /api/cases/{case_id}/notes`, `POST /api/cases/{case_id}/tasks`, `PATCH /api/tasks/{task_id}`
- `POST /api/cases/{case_id}/submissions`, `POST /api/cases/{case_id}/responses`
- `GET /api/policies`, `POST /api/policies/refresh`
- `POST /api/workflow`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/review/{run_id}`
- `GET /api/audit`, `GET /api/cases/{case_id}/bundle`

## Verification

```powershell
# From the repository root
uv run pytest -q
cd frontend
npm run build
```

The test suite uses isolated business and checkpoint databases. It covers case operations, submissions and late responses, event-based metrics, policy references, workflow privacy, stale and concurrent review guards, FHIR Bundle references, audit immutability, access control, and invalid inputs. The verification run on 9 December 2026 passed 15 tests.

## Operational boundary

CarePath coordinates records and handoffs. It does not decide medical necessity or coverage, guarantee an outcome, submit payer requests, or connect to an EHR or payer in this configuration. The export is a generic FHIR R4 collection Bundle and has not been validated for Da Vinci PAS conformance or a trading partner.

This local build is not prepared for real PHI or public multi-tenant service. A deployment would require organization-specific security risk analysis, identity and role controls, protected transport and storage, retention and backup policy, vendor agreements, monitoring and incident response, and payer/EHR connection approval and conformance testing.

