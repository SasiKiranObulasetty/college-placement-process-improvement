"""Pydantic schemas and domain constants for the Placement Process Improvement platform."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

FUNNEL_STAGES: tuple[str, ...] = ("REGISTERED", "OA", "TECHNICAL", "HR", "OFFERED")
TERMINAL_STAGES: tuple[str, ...] = ("OFFERED", "REJECTED", "WITHDRAWN")
ALL_APPLICATION_STAGES: tuple[str, ...] = (
    "REGISTERED",
    "OA",
    "TECHNICAL",
    "HR",
    "OFFERED",
    "REJECTED",
    "WITHDRAWN",
)
STAGE_RANK: dict[str, int] = {stage: idx for idx, stage in enumerate(FUNNEL_STAGES)}

PlacementStatus = Literal["UNPLACED", "PLACED", "OPTED_OUT"]
DriveTier = Literal["Super Dream", "Dream", "Core", "Mass"]
DriveStatus = Literal["OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
ApplicationStage = Literal[
    "REGISTERED",
    "OA",
    "TECHNICAL",
    "HR",
    "OFFERED",
    "REJECTED",
    "WITHDRAWN",
]
AlertSeverity = Literal["CRITICAL", "HIGH", "MEDIUM"]


class StudentCreate(BaseModel):
    """Payload to register a new student academic profile."""

    student_id: str = Field(..., min_length=3, max_length=40)
    full_name: str = Field(..., min_length=2, max_length=120)
    branch: str = Field(..., min_length=2, max_length=20)
    graduation_year: int = Field(default=2026, ge=2020, le=2035)
    cgpa: float = Field(..., ge=0.0, le=10.0)
    active_backlogs: int = Field(default=0, ge=0, le=20)
    tenth_pct: float = Field(..., ge=0.0, le=100.0)
    twelfth_pct: float = Field(..., ge=0.0, le=100.0)
    skills: str = Field(default="", max_length=500)
    placement_status: PlacementStatus = "UNPLACED"

    @field_validator("student_id", "full_name")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank or whitespace only")
        return cleaned

    @field_validator("branch")
    @classmethod
    def normalize_branch(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Branch cannot be blank")
        return cleaned


class StudentOut(StudentCreate):
    """Persisted student representation."""

    created_at: str


class DriveCreate(BaseModel):
    """Payload to create a campus placement drive."""

    drive_id: str = Field(..., min_length=3, max_length=40)
    company_name: str = Field(..., min_length=2, max_length=120)
    role_title: str = Field(..., min_length=2, max_length=120)
    tier: DriveTier = "Dream"
    ctc_lpa: float = Field(..., gt=0.0, le=200.0)
    min_cgpa: float = Field(..., ge=0.0, le=10.0)
    max_backlogs: int = Field(default=0, ge=0, le=20)
    allowed_branches: list[str] = Field(..., min_length=1)
    min_tenth_pct: float = Field(default=60.0, ge=0.0, le=100.0)
    min_twelfth_pct: float = Field(default=60.0, ge=0.0, le=100.0)
    allow_already_placed: bool = False
    registration_deadline: datetime
    drive_status: DriveStatus = "OPEN"
    stage_sla_days: int = Field(default=5, ge=1, le=60)

    @field_validator("drive_id", "company_name", "role_title")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank or whitespace only")
        return cleaned

    @field_validator("allowed_branches")
    @classmethod
    def normalize_branches(cls, branches: list[str]) -> list[str]:
        normalized = sorted({b.strip().upper() for b in branches if b.strip()})
        if not normalized:
            raise ValueError("allowed_branches must contain at least one branch code")
        return normalized


class DriveOut(BaseModel):
    """Persisted placement drive representation."""

    drive_id: str
    company_name: str
    role_title: str
    tier: DriveTier
    ctc_lpa: float
    min_cgpa: float
    max_backlogs: int
    allowed_branches: list[str]
    min_tenth_pct: float
    min_twelfth_pct: float
    allow_already_placed: bool
    registration_deadline: str
    drive_status: DriveStatus
    stage_sla_days: int
    created_at: str


class ApplicationCreate(BaseModel):
    """Payload to register an eligible student for a placement drive."""

    student_id: str = Field(..., min_length=1)
    drive_id: str = Field(..., min_length=1)
    notes: str = Field(default="", max_length=300)


class StageTransitionRequest(BaseModel):
    """Payload to advance or terminate an application's interview stage."""

    to_stage: ApplicationStage
    notes: str = Field(default="", max_length=300)


class ApplicationOut(BaseModel):
    """Application state returned by API endpoints."""

    application_id: str
    student_id: str
    student_name: str
    branch: str
    cgpa: float
    drive_id: str
    company_name: str
    role_title: str
    current_stage: ApplicationStage
    highest_stage_reached: Literal["REGISTERED", "OA", "TECHNICAL", "HR", "OFFERED"]
    outcome: Literal["ACTIVE", "OFFERED", "REJECTED", "WITHDRAWN"]
    registered_at: str
    stage_entered_at: str
    updated_at: str
    days_in_current_stage: float
    stage_sla_days: int
    is_sla_breached: bool


class EligibilityResult(BaseModel):
    """Outcome of checking one student against one drive."""

    is_eligible: bool
    failure_reasons: list[str]


class StudentDriveEligibilityItem(BaseModel):
    """Drive entry enriched with eligibility and application status for a student."""

    drive_id: str
    company_name: str
    role_title: str
    tier: DriveTier
    ctc_lpa: float
    min_cgpa: float
    max_backlogs: int
    allowed_branches: list[str]
    min_tenth_pct: float
    min_twelfth_pct: float
    allow_already_placed: bool
    registration_deadline: str
    drive_status: DriveStatus
    stage_sla_days: int
    is_eligible: bool
    failure_reasons: list[str]
    already_applied: bool
    application_id: str | None = None
    current_stage: str | None = None
    outcome: str | None = None
    hours_to_deadline: float
    can_register_now: bool


class FunnelStageMetric(BaseModel):
    """Single stage row in the conserved placement funnel."""

    stage: str
    count: int
    prev_stage_conv_pct: float
    from_eligible_pct: float
    from_registered_pct: float
    drop_off_to_next: int


class FunnelAnalyticsOut(BaseModel):
    """Full funnel KPI response."""

    drive_id: str | None
    branch: str | None
    stages: list[FunnelStageMetric]
    overall_eligible_to_offer_pct: float
    registered_to_offer_pct: float
    conservation_verified: bool


class StageBottleneckMetric(BaseModel):
    """Latency statistics for one active interview pipeline stage."""

    stage: str
    active_count: int
    completed_count: int
    avg_wait_days: float
    median_wait_days: float
    p90_wait_days: float
    max_wait_days: float
    sla_breach_count: int
    sla_breach_pct: float
    is_bottleneck: bool


class DriveBottleneckMetric(BaseModel):
    """Per-drive active bottleneck summary."""

    drive_id: str
    company_name: str
    role_title: str
    stage_sla_days: int
    active_applications: int
    sla_breach_count: int
    avg_active_wait_days: float
    max_active_wait_days: float
    worst_stage: str | None


class BottleneckAnalyticsOut(BaseModel):
    """Aggregated stage and drive bottleneck diagnostics."""

    primary_bottleneck_stage: str | None
    total_active_applications: int
    total_sla_breaches: int
    overall_avg_wait_days: float
    by_stage: list[StageBottleneckMetric]
    by_drive: list[DriveBottleneckMetric]


class DepartmentConversionMetric(BaseModel):
    """Branch-level funnel conversion and placement outcome metrics."""

    branch: str
    total_students: int
    placed_students: int
    opted_out_students: int
    eligible_opportunities: int
    registered_count: int
    oa_count: int
    technical_count: int
    hr_count: int
    offered_count: int
    registration_rate_pct: float
    offer_conversion_pct: float
    placement_rate_pct: float
    avg_offered_ctc_lpa: float


class AlertItem(BaseModel):
    """Actionable SLA or deadline alert."""

    alert_id: str
    alert_type: Literal[
        "REGISTRATION_DEADLINE_EXPIRED",
        "REGISTRATION_DEADLINE_URGENT",
        "STAGE_SLA_BREACH",
        "STAGE_SLA_WARNING",
    ]
    severity: AlertSeverity
    drive_id: str
    company_name: str
    title: str
    message: str
    recommended_action: str
    metric_value: float
    student_id: str | None = None
    application_id: str | None = None
    stage: str | None = None
