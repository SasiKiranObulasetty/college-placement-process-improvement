# Business Requirements Document (BRD)
## Project: College Placement Process Improvement

**Version:** 1.0  
**Audience:** Training & Placement (T&P) Cell, Department Placement Coordinators, Students, Academic Leadership  
**Status:** Implemented (v1.0)

---

## 1. Executive Summary
Campus placement operations currently rely on fragmented spreadsheets, ad-hoc messaging channels, and manual email shortlists. This fragmentation causes eligible students to miss registration deadlines, creates manual verification errors in eligibility screening, and hides multi-day bottlenecks between Online Assessments (OA), Technical interviews, and HR rounds.

The **College Placement Process Improvement** platform centralizes student profiles, placement drive rules, automated eligibility matching, stage-by-stage funnel tracking, latency bottleneck analysis, and proactive SLA deadline alerts into one unified system.

---

## 2. Problem Statement (As-Is Pain Points)
1. **Scattered Drive Notifications:** Placement announcements arrive across WhatsApp groups, notice boards, and emails, causing eligible students—especially across non-CS branches—to miss registration deadlines.
2. **Manual Eligibility Filtering Errors:** Coordinators repeatedly filter Excel sheets by CGPA, active backlogs, 10th/12th percentages, and branch eligibility, leading to both false rejections and ineligible applications reaching recruiters.
3. **Opaque Funnel Visibility:** Leadership lacks real-time conversion visibility across `Eligible -> Registered -> OA -> Technical -> HR -> Offered`, making it hard to distinguish low student awareness from assessment drop-offs.
4. **Unmonitored Stage Bottlenecks:** Candidates remain stuck in `OA` or `Technical` review for 7–14+ days without automated escalation, risking offer withdrawals or recruiter disengagement.
5. **No Proactive SLA Alerts:** Coordinators discover missed deadlines or stalled shortlists reactively instead of receiving prioritized alerts before SLA thresholds breach.

---

## 3. Business Objectives & Success Metrics

| Objective ID | Business Objective | Target KPI / Measure |
|---|---|---|
| **OBJ-01** | Eliminate missed eligible drives | 100% of eligible students see open drives and countdowns in a single Student Eligible Drives tracker |
| **OBJ-02** | Enforce zero-error eligibility screening | 0 ineligible registrations permitted; automated 6-rule eligibility validation on every registration |
| **OBJ-03** | Establish end-to-end funnel observability | Real-time conversion tracking with mathematical conservation across all 6 funnel stages |
| **OBJ-04** | Reduce stage turnaround bottlenecks | Automated stage latency tracking (`avg`, `median`, `p90`, `max` wait days) and SLA breach detection |
| **OBJ-05** | Enable department-level benchmarking | Branch-wise registration, interview conversion, placement rate, and average CTC reporting |

---

## 4. Scope

### 4.1 In-Scope (v1.0)
- **Student & Drive Registry:** SQLite-backed CRUD for student academic profiles and recruiter placement drives.
- **Automated Eligibility Engine:** Evaluates CGPA, active backlogs, branch allow-list, 10th/12th percentage cutoffs, placement status (`UNPLACED`, `PLACED`, `OPTED_OUT`), and drive status/deadline.
- **Funnel Analytics Engine:** Computes stage counts and stage-to-stage conversion rates (`Eligible -> Registered -> OA -> Technical -> HR -> Offered`) filterable by drive and branch.
- **Bottleneck Latency Analyzer:** Measures days stuck per active stage and historical stage transitions using `pandas`.
- **SLA & Deadline Alert Feed:** Prioritized (`CRITICAL`, `HIGH`, `MEDIUM`) alerts for urgent registration deadlines with unregistered eligible cohorts, expired open drives, SLA breaches, and SLA warnings.
- **Department Conversion Analytics:** Branch-level conversion and placement rate comparisons.
- **Web Dashboard UI:** Responsive single-page interface for Placement Funnel KPIs, Student Eligible Drives Tracker, and Bottleneck & Department Analytics.

### 4.2 Out-of-Scope (Future Phases)
- SSO/OAuth campus identity integration and role-based login.
- Automated email/SMS/WhatsApp push webhook delivery (alerts are surfaced via API and UI feed in v1.0).
- Resume parsing and AI interview scheduling.

---

## 5. Business Rules & Policies
1. **Strict Eligibility Gate (`BR-01`):** A student cannot register for a drive unless all eligibility criteria pass and the drive is `OPEN` prior to its `registration_deadline`.
2. **Placement Policy (`BR-02`):** Students with `placement_status = OPTED_OUT` are ineligible for all drives. Students with `placement_status = PLACED` are ineligible unless `allow_already_placed = true`.
3. **Automatic Status Promotion (`BR-03`):** Moving an application to `OFFERED` automatically transitions the student's `placement_status` to `PLACED`.
4. **Monotonic Funnel Progression (`BR-04`):** Active funnel advancement follows `REGISTERED -> OA -> TECHNICAL -> HR -> OFFERED` without backward stage regression; terminal exits (`REJECTED`, `WITHDRAWN`) preserve `highest_stage_reached` so funnel conservation always holds.
5. **SLA Threshold Governance (`BR-05`):** Each drive defines `stage_sla_days` (default `5` days). Active applications exceeding `stage_sla_days` trigger `STAGE_SLA_BREACH`; applications at `>= 75%` of `stage_sla_days` trigger `STAGE_SLA_WARNING`.

---

## 6. Stakeholders

| Stakeholder | Role | Primary Need |
|---|---|---|
| **Training & Placement Officer (TPO)** | Process Owner | Funnel conversion visibility, bottleneck identification, SLA enforcement |
| **Department Placement Coordinators** | Operational Users | Branch-level conversion rates, identifying unregistered eligible students |
| **Students** | End Users | Clear view of eligible vs. ineligible drives, failure reasons, deadlines, application stage |
| **Academic Dean / Leadership** | Executive Sponsor | Department placement rates, tier-wise offer outcomes, process efficiency metrics |
