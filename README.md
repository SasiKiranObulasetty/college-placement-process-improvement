# College Placement Process Improvement

A full-stack Business, Product, and Data Analytics platform designed to eliminate fragmented campus placement coordination, enforce automated multi-rule eligibility screening, quantify conversion across a conserved 6-stage hiring funnel, pinpoint stage-level latency bottlenecks, and surface proactive SLA and registration deadline alerts.

---

## Overview & Problem
Campus Training & Placement (T&P) cells frequently manage recruiter announcements, eligibility spreadsheets, assessment shortlists, and interview rounds across disconnected emails, chat groups, and ad-hoc forms. That fragmentation creates four measurable operational failures:
- **Missed placement drives:** Eligible students overlook short registration windows scattered across channels.
- **Eligibility screening errors:** Manual spreadsheet filtering by CGPA, backlogs, 10th/12th marks, and branch produces both ineligible submissions and false exclusions.
- **Blind spots in funnel conversion:** Coordinators lack real-time stage conversion visibility (`Eligible -> Registered -> OA -> Technical -> HR -> Offered`) by drive or department.
- **Unmonitored stage bottlenecks:** Candidates stall in `OA` or `Technical` review for days without SLA escalation.

## Motivation & Objectives
1. Centralize student profiles, recruiter drive specifications, and live applications in a normalized SQLite database.
2. Replace manual eligibility checks with a deterministic 6-rule Automated Eligibility Matcher enforced both in the student tracker and on `POST /api/applications`.
3. Guarantee strict mathematical funnel conservation (`Eligible >= Registered >= OA >= Technical >= HR >= Offered >= 0`) via monotonic stage tracking (`highest_stage_reached` + `stage_transitions` audit log).
4. Compute stage-level and drive-level wait latencies (`avg`, `median`, `p90`, `max` days) and department-level conversion rates using `pandas`.
5. Deliver a prioritized SLA & Deadline Alert Feed (`CRITICAL`, `HIGH`, `MEDIUM`) and an interactive web dashboard served directly at `/`.

---

## Key Features
- **Automated Eligibility Matcher:** Evaluates CGPA, active backlogs, allowed branches, 10th/12th percentages, and placement policy (`UNPLACED`, `PLACED`, `OPTED_OUT`, `allow_already_placed`), returning exact human-readable failure reasons.
- **Conserved Placement Funnel Engine:** Tracks `Eligible -> Registered -> OA -> Technical -> HR -> Offered` globally, per drive, or per branch with stage-to-stage and cumulative conversion percentages.
- **Bottleneck Latency Analyzer:** Measures active wait durations and completed `stage_transitions` latencies via `pandas` to highlight SLA breaches and the primary bottleneck stage.
- **Department Conversion Analytics:** Compares branches across total students, placed headcount, eligible opportunities, stage counts, registration rate, offer conversion rate, placement rate, and average offered CTC.
- **Proactive SLA & Deadline Alert Feed:** Flags expired open drives, open drives closing within 48 hours with unregistered eligible students, active SLA breaches, and approaching SLA warnings (`>= 75%` of `stage_sla_days`).
- **Complete BA / Product Artifacts (`docs/`):** Includes `BRD.md`, `FRD.md`, `User_Stories.md`, `Redesigned_Workflow.md`, and `ARCHITECTURE.md` aligned to the implemented codebase.
- **Interactive Dashboard (`/`):** Single-page web app with Placement Funnel KPIs, Student Eligible Drives Tracker (with one-click registration & stage progression), Bottleneck & Department Analytics, and validated Student/Drive creation modals.

---

## Tech Stack
- **Backend:** Python, FastAPI, Pydantic v2, SQLite (`sqlite3` with `PRAGMA foreign_keys = ON` and parameterized SQL), `pandas`
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (served via FastAPI `StaticFiles` at `/`)
- **Testing:** `pytest`, FastAPI `TestClient` (`httpx`)
- **Container / Cloud Configs:** Docker (`deploy/Dockerfile`, `deploy/docker-compose.yml`), Render (`deploy/render.yaml`)

---

## Architecture

```mermaid
flowchart LR
    UI["Frontend SPA (/)\nindex.html + styles.css + app.js"] -->|REST JSON /api/*| API["FastAPI App\nbackend/app.py"]
    API --> VAL["Pydantic v2 Schemas\nbackend/models.py"]
    API --> ELG["Eligibility Matcher\nservices/eligibility.py"]
    API --> APP["Stage Progression Gate\nservices/applications.py"]
    API --> ANA["Funnel, Bottleneck & Dept Engine (pandas)\nservices/analytics.py"]
    API --> ALT["SLA & Deadline Alert Engine\nservices/alerts.py"]
    ELG & APP & ANA & ALT --> DB["SQLite Persistence Layer\nbackend/db.py"]
    SEED["Synthetic Seed Data\ndata/placement_seed.json"] -->|Idempotent Startup Seed| DB
```

---

## Directory Structure

```text
College_Placement_Process_Improvement/
├── backend/
│   ├── __init__.py
│   ├── app.py                   # FastAPI routes, lifespan startup, static UI mount
│   ├── db.py                    # SQLite schema, connection context, idempotent seeding
│   ├── models.py                # Pydantic request/response schemas & validators
│   └── services/
│       ├── __init__.py
│       ├── alerts.py            # Deadline & stage SLA alert feed generator
│       ├── analytics.py         # pandas Funnel, Bottleneck & Department engines
│       ├── applications.py      # Registration gate & monotonic stage transitions
│       └── eligibility.py       # 6-rule eligibility matcher & cohort breakdown
├── data/
│   └── placement_seed.json      # Synthetic zero-PII seed cohort (20 students, 6 drives, 20 apps)
├── deploy/
│   ├── .env.example
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── render.yaml
├── docs/
│   ├── ARCHITECTURE.md
│   ├── BRD.md
│   ├── FRD.md
│   ├── Redesigned_Workflow.md
│   └── User_Stories.md
├── frontend/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── tests/
│   ├── __init__.py
│   ├── conftest.py              # Isolated tmp_path SQLite fixtures & TestClient
│   ├── test_alerts_and_sla.py
│   ├── test_eligibility.py
│   ├── test_funnel_and_analytics.py
│   └── test_negative_validation.py
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Prerequisites & Setup
1. **Python:** 3.11+ (tested on Python 3.14.0).
2. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `PLACEMENT_DB_PATH` | `data/placement.db` | Path to the SQLite database file (created & seeded automatically on first run if empty) |
| `HOST` | `0.0.0.0` | Uvicorn bind host (see `deploy/.env.example`) |
| `PORT` | `8000` | Uvicorn bind port |

---

## Verified Run & Test Commands

### Run the Web Application
From the project root:
```bash
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
Then open:
- **Dashboard UI:** `http://127.0.0.1:8000/`
- **Interactive API Docs (Swagger):** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/health`

### Run Automated Tests
Verified test execution from the project root:
```bash
python -m pytest tests -v
```
**Observed Test Result:** `18 passed, 0 failed` (`18 passed, 1 warning in 3.91s`), covering:
- Automated 6-rule eligibility evaluation, placement policy rules, student tracker & drive cohort endpoints (`tests/test_eligibility.py`)
- Global/drive/branch funnel math conservation, sequential stage advancement, student `PLACED` promotion, bottleneck latency analyzer, department analytics, and empty-DB edge cases (`tests/test_funnel_and_analytics.py`)
- Deterministic alert generation for expired deadlines, urgent unregistered cohorts, SLA breaches, and SLA warnings (`tests/test_alerts_and_sla.py`)
- Pydantic `422` validations, `404` lookups, `409` duplicate checks, ineligible/closed-drive registration `400` rejections, invalid stage transitions, and `/` UI smoke checks (`tests/test_negative_validation.py`)

---

## Deployment (`deploy/`)
Container and PaaS deployment definitions are provided in `deploy/`:
- `deploy/Dockerfile` and `deploy/docker-compose.yml` are ready for container environments with persistent SQLite volume mounting (`/app/data`) and a `/health` healthcheck. *(Note: Docker daemon is not installed on the local Windows build host, so the container image build was not executed locally.)*
- `deploy/render.yaml` provides a ready-to-use Render Python web service specification.

---

## Limitations
- **Single-node SQLite persistence:** Ideal for campus-scale cohorts and single-instance deployments; horizontal multi-replica scaling would require migrating `backend/db.py` to PostgreSQL.
- **No authentication / RBAC in v1.0:** Endpoints and dashboard tabs assume an internal T&P coordinator workspace without campus SSO login.
- **In-app alert feed only:** SLA and deadline alerts are surfaced via `/api/alerts` and the dashboard UI rather than pushed over external email/SMS/webhook channels.
