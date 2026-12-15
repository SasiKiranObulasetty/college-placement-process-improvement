# System Architecture
## Project: College Placement Process Improvement

---

## 1. Architectural Overview
The application follows a clean 3-tier modular architecture packaged for single-command local execution (`uvicorn backend.app:app`) and containerized deployment (`deploy/`):

```mermaid
flowchart LR
    UI["Frontend SPA (/)\nindex.html + styles.css + app.js"] -->|REST JSON /api/*| API["FastAPI App\nbackend/app.py"]
    API --> VAL["Pydantic v2 Schemas\nbackend/models.py"]
    API --> SVC1["Eligibility Service\nservices/eligibility.py"]
    API --> SVC2["Application Service\nservices/applications.py"]
    API --> SVC3["Analytics Engine (pandas)\nservices/analytics.py"]
    API --> SVC4["SLA Alert Engine\nservices/alerts.py"]
    SVC1 & SVC2 & SVC3 & SVC4 --> DB["SQLite Persistence Layer\nbackend/db.py"]
    SEED["JSON Seed Corpus\ndata/*.json"] -->|Idempotent Startup Seed| DB
```

---

## 2. Database Schema (SQLite)

Foreign key constraints are enforced (`PRAGMA foreign_keys = ON`) across four normalized tables:

1. **`students`**: `student_id` (PK), `full_name`, `branch`, `graduation_year`, `cgpa`, `active_backlogs`, `tenth_pct`, `twelfth_pct`, `skills`, `placement_status`, `created_at`
2. **`drives`**: `drive_id` (PK), `company_name`, `role_title`, `tier`, `ctc_lpa`, `min_cgpa`, `max_backlogs`, `allowed_branches` (JSON array), `min_tenth_pct`, `min_twelfth_pct`, `allow_already_placed`, `registration_deadline`, `drive_status`, `stage_sla_days`, `created_at`
3. **`applications`**: `application_id` (PK), `student_id` (FK), `drive_id` (FK), `current_stage`, `highest_stage_reached`, `outcome`, `registered_at`, `stage_entered_at`, `updated_at`, with `UNIQUE(student_id, drive_id)`
4. **`stage_transitions`**: `transition_id` (PK AUTOINCREMENT), `application_id` (FK), `from_stage`, `to_stage`, `entered_at`, `exited_at`, `duration_days`, `notes`

---

## 3. Core Service Modules

| Module | Responsibility | Key Invariants |
|---|---|---|
| `backend/db.py` | Connection factory, schema initialization, idempotent startup seeding from `data/` | Parameterized SQL (`?`), `PRAGMA foreign_keys = ON`, `sqlite3.Row` |
| `backend/models.py` | Pydantic request/response models and field validators | Rejects out-of-range CGPA/pct/backlogs/CTC at boundary (`422`) |
| `backend/services/eligibility.py` | 6-rule eligibility matcher for `(student, drive)` pairs | Deterministic rule evaluation returning `is_eligible` + `failure_reasons` |
| `backend/services/applications.py` | Registration gate + monotonic stage transition engine | Enforces eligibility on registration; auto-promotes student to `PLACED` on `OFFERED` |
| `backend/services/analytics.py` | `pandas`-powered Funnel, Bottleneck Latency, and Department Conversion engines | Funnel conservation: `Eligible >= Registered >= OA >= Technical >= HR >= Offered` |
| `backend/services/alerts.py` | Proactive deadline and stage SLA alert generator | Prioritizes `CRITICAL`, `HIGH`, `MEDIUM` with deterministic `reference_time` support |

---

## 4. API Surface Summary
- `GET /health` — Service & SQLite health check with entity counts
- `GET/POST /api/students`, `GET /api/students/{student_id}`, `GET /api/students/{student_id}/eligible-drives`
- `GET/POST /api/drives`, `GET /api/drives/{drive_id}`, `GET /api/drives/{drive_id}/eligible-students`
- `GET/POST /api/applications`, `PATCH /api/applications/{application_id}/stage`
- `GET /api/analytics/funnel`, `GET /api/analytics/bottlenecks`, `GET /api/analytics/departments`
- `GET /api/alerts`
- `GET /` — Static SPA frontend served via FastAPI
