# DependenX

**Intelligent microservice change-impact analysis.** Upload a repository and a change (Git diff or changed ZIP).
DependenX finds what changed, maps who depends on it, proves which services actually use the thing you touched,
scores the risk, explains it, and recommends the tests to run — before you merge.

> Pipeline: change detection → dependency discovery → impact analysis → risk scoring → AI explanation → test recommendation → dashboard & reports

## Stack (as specified in the blueprint)
React + Vite + TypeScript · Tailwind CSS · React Flow · Monaco Editor · FastAPI · NetworkX-style graph model ·
GitPython · PyYAML · Pydantic · Pytest · PostgreSQL (SQLite locally) · Gemini (optional) · Vercel + Render

## Run it locally
```bash
# 1. backend  (Python 3.11+)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# 2. frontend (Node 20+)
cd frontend
npm install
npm run dev            # http://localhost:5173  (proxies /api to :8000)
```
Open the app → **New analysis** → *Run this scenario*. Rain is on by default (toggle top-right: Off / Light / Storm).

Tests: `cd backend && pytest` (20 tests: diffing, safe ZIP, all four scenarios end-to-end, API, reports).

## Demo scenarios (sample e-commerce: payment, order, user, notification services)
| Scenario | Change | Result |
| --- | --- | --- |
| 1 Breaking API | `payment_status` → `status` (+ endpoint & event rename) | **84 HIGH** – Order and Notification confirmed broken, User unaffected |
| 2 Non-breaking | New optional fields | **0 LOW** – consumers unaffected |
| 3 Database column | `users.email` renamed | **74 HIGH** – Notification confirmed via SQL; Order unaffected |
| 4 Indirect | User Service endpoint renamed | **77 HIGH** – Order confirmed, Notification possible (indirect) |

## API
`GET /api/health` · `GET /api/samples` · `POST /api/repositories/sample|upload` · `POST /api/analysis/start` ·
`GET /api/analysis/{id}|latest` · `GET /api/dependencies/{id}` · `GET /api/impact/{id}` ·
`GET /api/reports/{id}?format=md|html|json` · `GET /api/history` · `GET /api/history/compare?a=&b=` · `GET /api/dashboard`

## Deploy
- **Backend → Render**: `render.yaml` (set `DATABASE_URL`, optional `GEMINI_API_KEY`, `FRONTEND_URL`).
- **Frontend → Vercel**: root `frontend/`, set `VITE_API_BASE_URL` to the Render URL.

## Security
Uploaded code is **never executed** – only parsed (AST / YAML / SQL text). ZIPs are extracted with traversal and symlink
rejection, file-count/size limits and an extension allow-list. Diffs are size-limited and path-checked. API keys stay
on the server. The AI step only receives structured findings and its output is validated against known service ids;
a deterministic rule-based explanation is always produced and used if Gemini is unavailable.

## Honest limitations
- Static analysis covers Python (FastAPI) code, OpenAPI, SQL DDL, YAML/JSON/env config. JS/TS services are not parsed yet.
- SQLAlchemy ORM models are not parsed (raw SQL and `schema.sql` are).
- Dynamic URLs that cannot be resolved statically are reported as POSSIBLE, never CONFIRMED.
- Risk weights are an explainable prototype heuristic, not a validated failure probability.
- GitHub OAuth (blueprint Level 3) is shown as planned; the prototype uses ZIP + diff upload.

See `docs/` for architecture, problem statement, demo script and the phase-by-phase build log.
