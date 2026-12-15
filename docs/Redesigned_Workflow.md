# Redesigned Placement Workflow (As-Is vs. To-Be)
## Project: College Placement Process Improvement

---

## 1. As-Is Process (Current Fragmented State)
In the legacy workflow:
1. Recruiter JD arrives via email to TPO -> manually pasted into WhatsApp / notice board.
2. Students manually guess eligibility -> fill generic Google Forms -> duplicates and ineligible entries proliferate.
3. Coordinators export CSVs -> manually apply Excel `IF()` filters for CGPA, backlogs, 10th/12th marks, and branch -> high error rate and 2–3 day delay before shortlist submission.
4. Shortlist updates (`OA`, `Technical`, `HR`, `Offer`) live in separate recruiter email threads -> no centralized stage timestamps, no bottleneck visibility, and no alerts when candidates sit idle for 10+ days.

---

## 2. To-Be Redesigned Process (Unified Platform)
The redesigned workflow eliminates manual Excel filtering, centralizes student discovery, enforces stage conservation, and automates SLA escalation:

```mermaid
flowchart TD
    A["Recruiter Shares JD & Eligibility Rules"] --> B["Coordinator Creates Drive (POST /api/drives)"]
    B --> C["Automated Eligibility Matcher Evaluates All Students"]
    C --> D{"Student Meets 6 Rules?"}
    D -- "No" --> E["Shown in Student Tracker as Ineligible + Exact Reasons"]
    D -- "Yes" --> F["Shown in Eligible Drives Tracker + Countdown"]
    F --> G{"Deadline <= 48h & Unregistered?"}
    G -- "Yes" --> H["SLA Alert Feed: REGISTRATION_DEADLINE_URGENT"]
    F --> I["Student Registers (POST /api/applications)"]
    I --> J["Eligibility & Deadline Gate Verified"]
    J --> K["Enters REGISTERED Stage + Timestamp Logged"]
    K --> L["Stage Progression: OA -> TECHNICAL -> HR -> OFFERED"]
    L --> M{"Days in Stage > SLA?"}
    M -- "Yes" --> N["Bottleneck Analyzer + STAGE_SLA_BREACH Alert"]
    L -- "OFFERED" --> O["Student Marked PLACED + Funnel & Dept KPIs Updated"]
```

---

## 3. Stage Transition State Machine
Every application follows a strict monotonic funnel state machine with timestamped `stage_transitions` records:

```mermaid
stateDiagram-v2
    [*] --> REGISTERED : Student registers (eligible & open)
    REGISTERED --> OA : Shortlisted for Online Assessment
    REGISTERED --> REJECTED : Screened out
    REGISTERED --> WITHDRAWN : Student withdraws
    OA --> TECHNICAL : Cleared OA
    OA --> REJECTED : Failed OA
    OA --> WITHDRAWN : Student withdraws
    TECHNICAL --> HR : Cleared Technical Round(s)
    TECHNICAL --> REJECTED : Failed Technical
    TECHNICAL --> WITHDRAWN : Student withdraws
    HR --> OFFERED : Final Offer Extended (Student -> PLACED)
    HR --> REJECTED : Failed HR
    HR --> WITHDRAWN : Student withdraws
    OFFERED --> [*]
    REJECTED --> [*]
    WITHDRAWN --> [*]
```

---

## 4. Process Improvement Impact Summary

| Dimension | As-Is Manual Process | To-Be Platform Workflow | Improvement Mechanism |
|---|---|---|---|
| **Drive Discovery** | Scattered WhatsApp/email notices | Single Student Eligible Drives Tracker | Real-time countdowns + eligibility badges |
| **Eligibility Verification** | Manual Excel filtering per drive | Automated 6-rule matcher on read & write | Zero ineligible applications (`400` rejection) |
| **Funnel Tracking** | Ad-hoc end-of-season headcount | Live 6-stage conserved funnel engine | `highest_stage_reached` preserves stage math |
| **Bottleneck Detection** | Reactive complaints from students | `pandas` stage latency & SLA breach engine | `avg/median/p90/max` wait days per stage |
| **Deadline Management** | Manual reminder messages | Prioritized `CRITICAL`/`HIGH`/`MEDIUM` feed | Auto-detects unregistered eligible cohorts |
