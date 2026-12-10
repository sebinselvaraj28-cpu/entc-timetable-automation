"""Timetable generation, editing, lifecycle, and heatmap schemas."""
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class VersionCreateBlankRequest(BaseModel):
    term_id: int
    name: str = Field(..., min_length=2, max_length=120)
    notes: str = ""


class VersionGenerateRequest(BaseModel):
    term_id: int
    name: str = Field(..., min_length=2, max_length=120)
    division_ids: list[int] | None = None
    max_time_seconds: float = Field(default=20.0, ge=1.0, le=20.0)
    random_seed: int = 42


class VersionStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(DRAFT|READY_FOR_REVIEW|PUBLISHED|ARCHIVED)$")
    confirm_publish: bool = False


class VersionSummaryOut(BaseModel):
    id: int
    term_id: int
    name: str
    status: str
    is_blank: bool
    parent_version_id: int | None
    notes: str
    created_by: str
    created_at: datetime
    published_at: datetime | None
    session_count: int


class SessionOut(BaseModel):
    id: int
    version_id: int
    load_id: int | None
    division_id: int
    division_name: str
    subject_id: int | None
    subject_code: str
    subject_name: str
    subject_short_name: str
    faculty_id: int | None
    faculty_code: str
    faculty_color: str
    room_id: int | None
    room_code: str
    practical_group_id: int | None
    practical_group_name: str | None
    day_of_week: int
    start_period: int
    duration_periods: int
    session_type: str
    is_locked: bool
    sync_group_id: str | None
    split_group_id: str | None
    split_part_index: int | None
    custom_label: str | None


class SessionCreateRequest(BaseModel):
    division_id: int
    subject_id: int | None = None
    faculty_id: int | None = None
    room_id: int | None = None
    practical_group_id: int | None = None
    day_of_week: int = Field(..., ge=0, le=6)
    start_period: int = Field(..., ge=1, le=10)
    duration_periods: int = Field(default=1, ge=1, le=4)
    session_type: str = Field(default="THEORY", pattern="^(THEORY|PRACTICAL|TUTORIAL|PROJECT|TRAINING|ACTIVITY|SPECIAL)$")
    is_locked: bool = False
    custom_label: str | None = Field(default=None, max_length=120)


class SessionUpdateRequest(BaseModel):
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_period: int | None = Field(default=None, ge=1, le=10)
    duration_periods: int | None = Field(default=None, ge=1, le=4)
    faculty_id: int | None = None
    room_id: int | None = None
    practical_group_id: int | None = None
    is_locked: bool | None = None
    custom_label: str | None = Field(default=None, max_length=120)
    move_sync_group: bool = True


class ConflictItemOut(BaseModel):
    code: str
    severity: str  # HARD | SOFT
    message: str
    day_of_week: int | None = None
    period_no: int | None = None
    division_name: str | None = None
    faculty_code: str | None = None
    room_code: str | None = None


class ValidationSummaryOut(BaseModel):
    version_id: int
    hard_conflicts: list[ConflictItemOut]
    soft_warnings: list[ConflictItemOut]
    is_valid: bool


class UtilizationCellOut(BaseModel):
    day_of_week: int
    period_no: int
    occupied: bool
    division_name: str = ""
    subject_short_name: str = ""
    session_type: str = ""
    faculty_code: str = ""
    batch_name: str = ""


class RoomHeatmapItemOut(BaseModel):
    room_id: int
    room_code: str
    room_name: str
    room_type: str
    occupied_slots: int
    total_slots: int
    utilization_pct: float
    cells: list[UtilizationCellOut]
