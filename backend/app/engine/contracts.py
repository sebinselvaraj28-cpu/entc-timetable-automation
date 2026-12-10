"""Pure Pydantic contracts for the V2 CP-SAT scheduling engine and validator."""
from __future__ import annotations

from pydantic import BaseModel, Field


class EngineRoom(BaseModel):
    id: int
    code: str
    name: str = ""
    room_type: str  # CLASSROOM | LAB | OTHER
    active: bool = True


class EngineDivision(BaseModel):
    id: int
    name: str
    home_room_id: int | None = None
    batch_ids: list[int] = Field(default_factory=list)


class EngineFaculty(BaseModel):
    id: int
    code: str
    is_external: bool = False
    max_weekly_hours: int | None = 20
    max_daily_hours: int | None = 4
    blocked_slots: list[tuple[int, int]] = Field(default_factory=list)  # (day_of_week, period_no)
    unavailable_days: list[int] = Field(default_factory=list)


class EngineLoadItem(BaseModel):
    load_id: int
    division_id: int
    subject_id: int
    subject_short_name: str
    faculty_id: int | None = None
    faculty_code: str = "NONE"
    faculty_is_external: bool = False
    session_type: str  # THEORY | PRACTICAL | TUTORIAL | PROJECT | TRAINING | ACTIVITY
    weekly_hours: int
    block_size: int = 1
    group_ids: list[int] = Field(default_factory=list)
    preferred_room_id: int | None = None
    batch_scheduling_mode: str = "COORDINATED"
    is_mandatory: bool = True


class EngineSessionSnapshot(BaseModel):
    session_id: int | None = None
    load_id: int | None = None
    division_id: int
    subject_id: int | None = None
    subject_short_name: str = ""
    faculty_id: int | None = None
    faculty_code: str = "NONE"
    faculty_is_external: bool = False
    room_id: int | None = None
    room_code: str = ""
    practical_group_id: int | None = None
    day_of_week: int
    start_period: int
    duration_periods: int = 1
    session_type: str = "THEORY"
    is_locked: bool = False
    sync_group_id: str | None = None
    split_group_id: str | None = None
    split_part_index: int | None = None
    custom_label: str | None = None


class EngineConfig(BaseModel):
    days_count: int = 5
    schedulable_periods: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6])
    max_practicals_per_day: int = 2
    min_lecture_only_mornings: int = 3
    max_time_seconds: float = 20.0
    random_seed: int = 42
    num_workers: int = 4


class EngineInput(BaseModel):
    divisions: list[EngineDivision]
    rooms: list[EngineRoom]
    faculty: list[EngineFaculty]
    loads: list[EngineLoadItem]
    locked_sessions: list[EngineSessionSnapshot] = Field(default_factory=list)
    config: EngineConfig = Field(default_factory=EngineConfig)


class UnscheduledItem(BaseModel):
    load_id: int
    division_id: int
    subject_short_name: str
    session_type: str
    missing_hours: int
    reason: str


class EngineOutput(BaseModel):
    feasible: bool
    status_label: str
    solve_time_ms: int
    sessions: list[EngineSessionSnapshot] = Field(default_factory=list)
    unscheduled: list[UnscheduledItem] = Field(default_factory=list)


class ValidationConflict(BaseModel):
    code: str
    severity: str  # HARD | SOFT
    message: str
    day_of_week: int | None = None
    period_no: int | None = None
    division_name: str | None = None
    faculty_code: str | None = None
    room_code: str | None = None
