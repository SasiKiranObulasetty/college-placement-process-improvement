# User Stories & Acceptance Criteria
## Project: College Placement Process Improvement

---

## Epic 1: Automated Eligibility & Student Drive Discovery

### US-01: View Eligible & Ineligible Placement Drives with Reasons
**As a** final-year student  
**I want to** see every active placement drive along with whether I am eligible and the exact criteria I missed if ineligible  
**So that** I never miss a deadline for a qualifying company or waste time applying to ineligible drives.

**Acceptance Criteria:**
- Selecting a student in the Student Eligible Drives Tracker (`GET /api/students/{student_id}/eligible-drives`) displays their CGPA, branch, active backlogs, 10th/12th percentages, and placement status.
- Each drive displays an `Eligible` or `Ineligible` badge, CTC (LPA), tier, registration deadline countdown, and specific failure reasons (e.g., `"CGPA 7.10 < required 7.50"`, `"Active backlogs 1 > max 0"`, `"Branch MECH not in allowed ['CSE', 'IT']"`).
- Eligible open drives where the student has not yet applied provide a one-click **Register** button.

### US-02: Enforce Eligibility Gate on Registration
**As a** Training & Placement Coordinator  
**I want** the system to automatically block ineligible or past-deadline registrations  
**So that** recruiter shortlists remain 100% compliant without manual spreadsheet checks.

**Acceptance Criteria:**
- `POST /api/applications` validates all 6 eligibility rules plus open status and deadline.
- Ineligible registration attempts return HTTP `400` with explicit failure reasons.
- Duplicate `(student_id, drive_id)` applications return HTTP `409`.
- Expired or closed drive registration attempts return HTTP `400`.

---

## Epic 2: Funnel Observability & Stage Progression

### US-03: Track End-to-End Placement Funnel Conversion
**As a** Training & Placement Officer (TPO)  
**I want to** inspect conversion rates across `Eligible -> Registered -> OA -> Technical -> HR -> Offered` globally, by drive, or by department  
**So that** I can diagnose whether placement gaps stem from low registration or technical interview attrition.

**Acceptance Criteria:**
- `GET /api/analytics/funnel` returns counts and conversion percentages for all 6 stages.
- Funnel conservation strictly holds: `Eligible >= Registered >= OA >= Technical >= HR >= Offered >= 0`.
- Filtering by `drive_id` or `branch` updates KPI cards and conversion bars dynamically in the dashboard.

### US-04: Advance Candidate Interview Stages with Audit Trail
**As a** Placement Coordinator  
**I want to** move registered students through `OA -> Technical -> HR -> Offered` (or `Rejected` / `Withdrawn`)  
**So that** stage durations are accurately recorded and student placement status updates automatically upon offer.

**Acceptance Criteria:**
- `PATCH /api/applications/{application_id}/stage` enforces valid forward transitions and rejects invalid backward or post-terminal transitions with HTTP `400`.
- Every transition closes the prior `stage_transitions` record with computed `duration_days`.
- Transitioning to `OFFERED` automatically sets the student's `placement_status` to `PLACED`.

---

## Epic 3: Bottleneck Latency & SLA Alerting

### US-05: Analyze Days Stuck per Stage (Bottleneck Latency)
**As a** TPO  
**I want to** see average, median, p90, and max wait days per interview stage and per drive  
**So that** I can follow up with recruiters or exam proctors where candidates are stalling.

**Acceptance Criteria:**
- `GET /api/analytics/bottlenecks` computes stage-level and drive-level latency metrics via `pandas`.
- Stages exceeding `drive.stage_sla_days` increment `sla_breach_count`.
- The dashboard highlights the primary bottleneck stage clearly.

### US-06: Monitor Proactive SLA & Deadline Alerts
**As a** Department Placement Coordinator  
**I want** a prioritized alert feed showing drives closing within 48 hours with unregistered eligible students and candidates breaching stage SLAs  
**So that** I can intervene before deadlines expire or offers are lost.

**Acceptance Criteria:**
- `GET /api/alerts` emits `CRITICAL`, `HIGH`, and `MEDIUM` alerts sorted by severity and urgency.
- Open drives closing within 48 hours with `unregistered_eligible_count > 0` emit `REGISTRATION_DEADLINE_URGENT` alerts.
- Open drives past deadline emit `REGISTRATION_DEADLINE_EXPIRED` alerts.
- Stalled active applications emit `STAGE_SLA_BREACH` (`> stage_sla_days`) or `STAGE_SLA_WARNING` (`>= 75%` of SLA).

---

## Epic 4: Department Analytics & Master Data

### US-07: Compare Department-Wise Placement Conversion
**As an** Academic Dean / HOD  
**I want to** compare branches (`CSE`, `IT`, `ECE`, `EEE`, `MECH`, `AIDS`) on total students, eligible opportunities, registrations, offers, conversion rates, placement rates, and average CTC  
**So that** departments can target mock OAs and technical training where conversion drops.

**Acceptance Criteria:**
- `GET /api/analytics/departments` returns per-branch metrics calculated from persisted student, drive, and application tables.
- Dashboard renders a clean Department Conversion table and highlights top/lagging conversion stages.

### US-08: Onboard New Students and Placement Drives
**As a** Placement Coordinator  
**I want to** register new student profiles and create new placement drives through validated forms  
**So that** eligibility matching and SLA tracking immediately apply to new cohorts and companies.

**Acceptance Criteria:**
- `POST /api/students` and `POST /api/drives` validate payloads via Pydantic (HTTP `422` on invalid CGPA, backlogs, percentages, CTC, or empty branch list).
- Newly created drives immediately appear in every student's Eligible Drives Tracker and trigger SLA/deadline monitoring.
