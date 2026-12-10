"""Academic setup, rooms, faculty, subjects, loads, and schedule settings schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class TermCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    is_active: bool = True


class TermOut(BaseModel):
    id: int
    name: str
    is_active: bool


class RoomCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    room_type: str = Field(default="CLASSROOM", pattern="^(CLASSROOM|LAB|OTHER)$")
    active: bool = True
    notes: str = ""


class RoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    room_type: str | None = Field(default=None, pattern="^(CLASSROOM|LAB|OTHER)$")
    active: bool | None = None
    notes: str | None = None


class RoomOut(BaseModel):
    id: int
    code: str
    name: str
    room_type: str
    active: bool
    notes: str


class DivisionCreate(BaseModel):
    term_id: int
    name: str = Field(..., min_length=1, max_length=30)
    year_level: str = ""
    home_room_id: int | None = None


class DivisionOut(BaseModel):
    id: int
    term_id: int
    name: str
    year_level: str
    home_room_id: int | None
    home_room_code: str = ""


class BatchGroupCreate(BaseModel):
    division_id: int
    name: str = Field(..., min_length=1, max_length=40)
    group_type: str = Field(default="FIXED_BATCH", pattern="^(FIXED_BATCH|OPERATIONAL_GROUP)$")


class BatchGroupOut(BaseModel):
    id: int
    division_id: int
    division_name: str = ""
    name: str
    group_type: str


class FacultyCommitmentIn(BaseModel):
    commitment_type: str = Field(..., pattern="^(BLOCKED_SLOT|UNAVAILABLE_DAY|EXTERNAL_HOURS)$")
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    period_no: int | None = Field(default=None, ge=1, le=10)
    weekly_hours: int = Field(default=0, ge=0, le=40)
    notes: str = ""


class FacultyCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=24)
    full_name: str = Field(..., min_length=1, max_length=120)
    color_hex: str = Field(default="#1E3A5F", max_length=20)
    max_weekly_hours: int | None = Field(default=20, ge=0, le=60)
    max_daily_hours: int | None = Field(default=4, ge=0, le=12)
    max_consecutive_hours: int | None = Field(default=3, ge=0, le=10)
    is_external: bool = False
    active: bool = True


class FacultyUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    color_hex: str | None = Field(default=None, max_length=20)
    max_weekly_hours: int | None = Field(default=None, ge=0, le=60)
    max_daily_hours: int | None = Field(default=None, ge=0, le=12)
    max_consecutive_hours: int | None = Field(default=None, ge=0, le=10)
    active: bool | None = None


class FacultyOut(BaseModel):
    id: int
    code: str
    full_name: str
    color_hex: str
    max_weekly_hours: int | None
    max_daily_hours: int | None
    max_consecutive_hours: int | None
    is_external: bool
    active: bool
    assigned_weekly_hours: int = 0
    assigned_subjects: list[str] = Field(default_factory=list)
    assigned_classes: list[str] = Field(default_factory=list)


class SubjectCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=160)
    short_name: str = Field(..., min_length=1, max_length=40)
    subject_kind: str = Field(default="REGULAR", pattern="^(REGULAR|TRAINING|ACTIVITY|PROJECT)$")
    is_compulsory: bool = True
    batch_scheduling_mode: str = Field(default="COORDINATED", pattern="^(COORDINATED|INDEPENDENT)$")


class SubjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    short_name: str | None = Field(default=None, min_length=1, max_length=40)
    subject_kind: str | None = Field(default=None, pattern="^(REGULAR|TRAINING|ACTIVITY|PROJECT)$")
    is_compulsory: bool | None = None
    is_archived: bool | None = None
    batch_scheduling_mode: str | None = Field(default=None, pattern="^(COORDINATED|INDEPENDENT)$")


class SubjectOut(BaseModel):
    id: int
    code: str
    name: str
    short_name: str
    subject_kind: str
    is_compulsory: bool
    is_archived: bool
    batch_scheduling_mode: str


class AcademicLoadCreate(BaseModel):
    term_id: int
    division_id: int
    subject_id: int
    faculty_id: int | None = None
    session_type: str = Field(default="THEORY", pattern="^(THEORY|PRACTICAL|TUTORIAL|PROJECT|TRAINING|ACTIVITY)$")
    weekly_hours: int = Field(..., ge=1, le=20)
    block_size: int = Field(default=1, ge=1, le=4)
    group_ids: list[int] = Field(default_factory=list)
    preferred_room_id: int | None = None
    is_mandatory: bool = True
    notes: str = ""


class AcademicLoadUpdate(BaseModel):
    faculty_id: int | None = None
    session_type: str | None = Field(default=None, pattern="^(THEORY|PRACTICAL|TUTORIAL|PROJECT|TRAINING|ACTIVITY)$")
    weekly_hours: int | None = Field(default=None, ge=1, le=20)
    block_size: int | None = Field(default=None, ge=1, le=4)
    group_ids: list[int] | None = None
    preferred_room_id: int | None = None
    is_mandatory: bool | None = None
    active: bool | None = None
    notes: str | None = None


class AcademicLoadOut(BaseModel):
    id: int
    term_id: int
    division_id: int
    division_name: str
    subject_id: int
    subject_code: str
    subject_name: str
    subject_short_name: str
    faculty_id: int | None
    faculty_code: str
    session_type: str
    weekly_hours: int
    block_size: int
    group_ids: list[int]
    group_names: list[str]
    preferred_room_id: int | None
    is_mandatory: bool
    active: bool
    notes: str


class LoadVerificationRow(BaseModel):
    load_id: int
    division_name: str
    subject_short_name: str
    session_type: str
    faculty_code: str
    required_hours: int
    scheduled_hours: int
    difference_hours: int
    status: str  # MATCH | MISSING | EXCESS


class LoadVerificationSummary(BaseModel):
    version_id: int | None
    total_required_hours: int
    total_scheduled_hours: int
    missing_count: int
    rows: list[LoadVerificationRow]


class PeriodConfigItem(BaseModel):
    period_no: int = Field(..., ge=1, le=10)
    label: str
    start_time: str
    end_time: str
    duration_minutes: int = Field(..., ge=15, le=180)
    is_p7: bool = False
    is_locked: bool = False


class BreakBandItem(BaseModel):
    id: str
    label: str
    after_period: int = Field(..., ge=1, le=9)
    start_time: str
    end_time: str
    duration_minutes: int = Field(..., ge=5, le=120)


class ScheduleSettingsPayload(BaseModel):
    days: list[str] = Field(default_factory=lambda: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
    periods: list[PeriodConfigItem]
    breaks: list[BreakBandItem]
    p7_duration_minutes: int = Field(default=45, ge=15, le=120)
    p7_locked: bool = False
    lab_target_utilization_pct: float = Field(default=50.0, ge=0.0, le=100.0)
