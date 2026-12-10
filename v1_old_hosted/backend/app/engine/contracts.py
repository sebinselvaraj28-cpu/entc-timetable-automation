"""Pure Pydantic contracts for JSON-in / JSON-out decoupled scheduling."""
from __future__ import annotations

from pydantic import BaseModel, Field


class SolverRoom(BaseModel):
    id: int
    code: str
    room_type: str  # CLASSROOM | LAB | OTHER
    name: str = ""
    capacity: int | None = None
    floor: str | None = None
    active: bool = True


class SolverDivision(BaseModel):
    id: int
    name: str
    year_level: str = ""
    home_classroom_id: int | None = None
    home_room_code: str = ""
    group_ids: list[int] = Field(default_factory=list)
    student_count: int | None = None


class SolverWorkingPeriod(BaseModel):
    day_of_week: int
    period_no: int
    start_time: str = ""
    end_time: str = ""
    duration_minutes: int = 60
    slot_category: str = "REGULAR"
    is_schedulable: bool = True


class SolverGroup(BaseModel):
    id: int
    division_id: int
    name: str
    group_type: str  # FIXED_BATCH | OPERATIONAL_GROUP
    subject_id: int | None = None
    student_count: int | None = None


class SolverFacultyCommitment(BaseModel):
    faculty_id: int
    commitment_type: str  # BLOCKED_SLOT | UNAVAILABLE_DAY | EXTERNAL_HOURS
    day_of_week: int | None = None
    period_no: int | None = None
    weekly_hours: int = 0


class SolverFaculty(BaseModel):
    id: int
    code: str
    full_name: str
    project_seminar_hours: int = 0
    max_weekly_hours: int | None = None
    max_daily_hours: int | None = None
    max_consecutive_hours: int | None = None
    color_hex: str | None = None
    reported_teaching_hours: int = 0
    commitments: list[SolverFacultyCommitment] = Field(default_factory=list)


class SolverRoomPreference(BaseModel):
    subject_id: int
    room_id: int
    priority_rank: int = 1
    is_required: bool = False


class SolverTaskRequirement(BaseModel):
    requirement_id: int
    faculty_id: int | None = None
    secondary_faculty_id: int | None = None
    display_faculty_code: str
    attribution_status: str = "CONFIRMED"
    verification_status: str = "CONFIRMED"
    subject_id: int
    subject_name: str
    subject_short_name: str
    subject_kind: str = "REGULAR"
    division_id: int | None = None
    division_name: str = ""
    session_type: str  # THEORY | PRACTICAL | TUTORIAL | PROJECT | TRAINING | ACTIVITY | SPECIAL
    group_ids: list[int] = Field(default_factory=list)
    weekly_hours: int
    block_size: int = 1
    priority_tier: int = 1
    preferred_periods: list[int] = Field(default_factory=list)
    syllabus_hours: int | None = None
    is_provisional: bool = False
    is_excluded: bool = False
    is_supplementary: bool = False
    batch_scheduling_mode: str = "COORDINATED"
    attendance_count: int | None = None
    notes: str = ""


class SolverSessionSnapshot(BaseModel):
    session_id: int | None = None
    requirement_id: int | None = None
    faculty_id: int | None = None
    secondary_faculty_id: int | None = None
    display_faculty_code: str
    attribution_status: str = "CONFIRMED"
    subject_id: int | None = None
    subject_name: str = ""
    subject_short_name: str = ""
    division_id: int
    division_name: str = ""
    practical_group_id: int | None = None
    practical_group_name: str | None = None
    room_id: int
    room_code: str = ""
    day_of_week: int
    start_period: int
    duration_periods: int = 1
    session_type: str
    is_locked: bool = False
    is_provisional: bool = False
    sync_group_id: str | None = None
    split_group_id: str | None = None
    split_part_index: int | None = None
    custom_label: str | None = None
    allow_p7_slot: bool = False
    notes: str = ""


class SolverConfig(BaseModel):
    random_seed: int = 42
    max_time_seconds: int = 45
    num_workers: int = 8
    perturbation_penalty: int = 0
    distribute_practicals: bool = True
    max_practical_blocks_per_day_per_div: int = 2
    min_lecture_only_mornings_per_div: int = 3
    target_practical_days_per_div: int = 2
    prefer_parallel_batch_practicals: bool = True
    max_faculty_daily_hours: int = 4
    max_faculty_weekly_hours: int = 20
    max_faculty_consecutive_hours: int = 3
    optimize_lab_utilization: bool = False
    target_lab_utilization_pct: float = 50.0
    balance_faculty_workload: bool = False
    allow_faculty_reassignment: bool = False
    allow_partial_draft: bool = False
    enforce_excess_hours_as_hard: bool = True
    enforce_max_2_practical_slots: bool = True
    enforce_min_3_lecture_mornings: bool = True
    enforce_p7_outside_syllabus: bool = True
    enforce_lab_only_practical: bool = False
    enforce_classroom_only_theory: bool = True
    entire_p7_locked: bool = False
    p7_duration_minutes: int = 45
    morning_periods: list[int] = Field(default_factory=lambda: [1, 2])


class SolverInput(BaseModel):
    term_name: str = "2026-27 Term-II"
    rooms: list[SolverRoom]
    divisions: list[SolverDivision]
    groups: list[SolverGroup]
    faculty: list[SolverFaculty]
    room_preferences: list[SolverRoomPreference] = Field(default_factory=list)
    requirements: list[SolverTaskRequirement]
    locked_sessions: list[SolverSessionSnapshot] = Field(default_factory=list)
    baseline_sessions: list[SolverSessionSnapshot] = Field(default_factory=list)
    soft_pinned_sessions: list[SolverSessionSnapshot] = Field(default_factory=list)
    frozen_division_ids: list[int] = Field(default_factory=list)
    blocked_room_slots: list[tuple[int, int, int]] = Field(default_factory=list)
    working_periods: list[SolverWorkingPeriod] = Field(default_factory=list)
    excluded_breaks: list[dict] = Field(default_factory=list)
    config: SolverConfig = Field(default_factory=SolverConfig)


class SolverUnscheduledItem(BaseModel):
    requirement_id: int
    division_name: str
    subject_name: str
    faculty_display: str
    session_type: str
    target_group_labels: str
    required_hours: int
    scheduled_hours: int
    remaining_hours: int
    status: str  # PARTIALLY SCHEDULED | UNSCHEDULED
    reason: str


class FacultyMetric(BaseModel):
    faculty_id: int
    code: str
    full_name: str
    scheduled_teaching_hours: int
    required_teaching_hours: int
    slot_occupancy_hours: int
    project_seminar_hours: int
    external_reserved_hours: int
    total_workload_hours: int
    reported_teaching_hours: int


class DivisionMetric(BaseModel):
    division_id: int
    division_name: str
    required_hours: int
    scheduled_hours: int
    unscheduled_hours: int
    theory_hours: int
    practical_occupancy_hours: int
    status: str


class GroupMetric(BaseModel):
    group_id: int
    division_name: str
    group_name: str
    group_type: str
    required_hours: int
    scheduled_hours: int


class RoomMetric(BaseModel):
    room_id: int
    room_code: str
    room_type: str
    scheduled_hours: int
    available_hours: int = 30
    utilization_pct: float


class LabSlotHeatCell(BaseModel):
    day_of_week: int
    day_name: str
    period_no: int
    occupied: bool
    division_name: str = ""
    group_name: str = ""
    subject_short_name: str = ""
    faculty_code: str = ""


class LabUtilizationRoom(BaseModel):
    room_id: int
    room_code: str
    room_name: str = ""
    occupied_hours: int
    available_hours: int = 30
    unused_hours: int
    utilization_pct: float
    daily_occupied_hours: dict[str, int] = Field(default_factory=dict)
    daily_utilization_pct: dict[str, float] = Field(default_factory=dict)
    heatmap: list[LabSlotHeatCell] = Field(default_factory=list)


class LabUtilizationSummary(BaseModel):
    target_utilization_pct: float = 50.0
    working_hours_per_day: int = 6
    total_available_hours: int
    occupied_hours: int
    unused_hours: int
    overall_utilization_pct: float
    max_feasible_utilization_pct: float
    target_achieved: bool
    advisory_note: str = ""
    labs: list[LabUtilizationRoom] = Field(default_factory=list)


class RoomCellSessionDetail(BaseModel):
    session_id: int | None = None
    division_id: int
    division_name: str
    subject_id: int | None = None
    subject_name: str = ""
    subject_short_name: str = ""
    faculty_id: int | None = None
    faculty_code: str = ""
    faculty_name: str = ""
    practical_group_name: str = ""
    session_type: str
    is_locked: bool = False
    usage_category: str = ""
    usage_classification: str = ""


class RoomSlotHeatCell(BaseModel):
    day_of_week: int
    day_name: str
    day_label: str = ""
    period_no: int
    start_time: str = ""
    end_time: str = ""
    time_range_label: str = ""
    duration_minutes: int = 60
    available_hours: float = 1.0
    occupied_hours: float = 0.0
    free_hours: float = 1.0
    utilization_pct: float = 0.0
    occupied: bool = False
    is_available: bool = True
    is_p7: bool = False
    is_locked: bool = False
    has_conflict: bool = False
    session_type: str = "FREE"
    usage_category: str = "FREE"
    usage_classification: str = "Free / Available"
    division_name: str = ""
    subject_name: str = ""
    subject_short_name: str = ""
    faculty_code: str = ""
    faculty_name: str = ""
    batch_name: str = ""
    p7_activity_title: str = ""
    session_ids: list[int] = Field(default_factory=list)
    sessions: list[RoomCellSessionDetail] = Field(default_factory=list)


class RoomDayUtilization(BaseModel):
    day_of_week: int
    day_name: str
    day_label: str
    available_hours: float
    occupied_hours: float
    free_hours: float
    utilization_pct: float
    lecture_hours: float
    practical_hours: float
    classroom_practical_hours: float = 0.0
    free_periods_count: int
    occupied_periods_count: int
    free_period_nos: list[int] = Field(default_factory=list)


class RoomUtilizationRoom(BaseModel):
    room_id: int
    room_code: str
    room_name: str = ""
    room_type: str
    capacity: int | None = None
    floor: str | None = None
    home_division_name: str = ""
    active: bool = True
    blocked_slots_count: int = 0
    available_hours: float
    occupied_hours: float
    free_hours: float
    utilization_pct: float
    lecture_hours: float
    practical_hours: float
    classroom_practical_hours: float = 0.0
    free_periods_count: int = 0
    occupied_periods_count: int = 0
    free_slots: list[dict] = Field(default_factory=list)
    heaviest_days: list[str] = Field(default_factory=list)
    lightest_days: list[str] = Field(default_factory=list)
    daily_summary: list[RoomDayUtilization] = Field(default_factory=list)
    daily_occupied_hours: dict[str, float] = Field(default_factory=dict)
    daily_utilization_pct: dict[str, float] = Field(default_factory=dict)
    heatmap: list[RoomSlotHeatCell] = Field(default_factory=list)


class RoomUtilizationSummary(BaseModel):
    p7_duration_minutes: int = 45
    working_days_count: int = 5
    working_periods_per_day: int = 7
    hours_per_room_week: float = 33.75
    excluded_breaks: list[dict] = Field(default_factory=list)
    total_rooms: int = 0
    classroom_count: int = 0
    lab_count: int = 0
    other_room_count: int = 0
    total_available_hours: float = 0.0
    occupied_hours: float = 0.0
    free_hours: float = 0.0
    overall_utilization_pct: float = 0.0
    classroom_available_hours: float = 0.0
    classroom_occupied_hours: float = 0.0
    classroom_utilization_pct: float = 0.0
    lab_available_hours: float = 0.0
    lab_occupied_hours: float = 0.0
    lab_utilization_pct: float = 0.0
    total_lecture_hours: float = 0.0
    total_practical_hours: float = 0.0
    classroom_practical_hours: float = 0.0
    total_free_periods: int = 0
    highest_utilized_rooms: list[str] = Field(default_factory=list)
    lowest_utilized_rooms: list[str] = Field(default_factory=list)
    most_free_periods_rooms: list[str] = Field(default_factory=list)
    rooms_with_classroom_practicals: list[str] = Field(default_factory=list)
    rooms: list[RoomUtilizationRoom] = Field(default_factory=list)


class OccupancyMetricsSummary(BaseModel):
    faculty_metrics: list[FacultyMetric]
    division_metrics: list[DivisionMetric]
    group_metrics: list[GroupMetric]
    room_metrics: list[RoomMetric]
    lab_utilization: LabUtilizationSummary | None = None
    room_utilization: RoomUtilizationSummary | None = None


class CascadeAlternative(BaseModel):
    day_of_week: int
    day_name: str
    start_period: int
    mode: str  # DIRECT | CASCADE
    moved_count: int = 0
    summary: str = ""


class SessionDiffItem(BaseModel):
    change_type: str  # ADDED | REMOVED | MOVED | UNCHANGED
    subject_name: str
    division_name: str
    practical_group_name: str | None = None
    faculty_display: str
    from_slot: str | None = None
    to_slot: str | None = None
    session_id: int | None = None


class ValidationNotification(BaseModel):
    id: str
    severity: str  # GREEN | YELLOW | RED
    rule_code: str
    title: str
    division_name: str = ""
    day_of_week: int | None = None
    day_name: str = ""
    start_period: int | None = None
    subject_name: str = ""
    faculty_code: str = ""
    room_code: str = ""
    explanation: str
    suggested_fix: str = ""
    affected_session_ids: list[int] = Field(default_factory=list)


class MoveValidationResult(BaseModel):
    status: str  # GREEN | YELLOW | RED
    category: str = "DIRECT_VALID"  # DIRECT_VALID | CASCADE_REQUIRED | IMPOSSIBLE
    allowed: bool
    requires_cascade: bool = False
    health: str  # VALID | WARNINGS | INVALID
    summary_message: str
    notifications: list[ValidationNotification] = Field(default_factory=list)
    hard_errors: list[ValidationNotification] = Field(default_factory=list)
    warnings: list[ValidationNotification] = Field(default_factory=list)
    affected_session_ids: list[int] = Field(default_factory=list)
    cascade_diff: list[SessionDiffItem] = Field(default_factory=list)
    cascade_moved_count: int = 0
    alternatives: list[CascadeAlternative] = Field(default_factory=list)
    pre_existing_conflicts: list[ValidationNotification] = Field(default_factory=list)
    newly_introduced_conflicts: list[ValidationNotification] = Field(default_factory=list)
    resolved_conflicts: list[ValidationNotification] = Field(default_factory=list)


class CrossCheckReport(BaseModel):
    checks: dict[str, bool]
    hard_conflicts: list[str]
    warnings: list[str]
    passed: bool
    health: str = "VALID"  # VALID | WARNINGS | INVALID
    notifications: list[ValidationNotification] = Field(default_factory=list)


class DivisionWeeklySummary(BaseModel):
    division_id: int
    division_name: str
    practical_focused_days: int
    theory_focused_days: int
    mixed_days: int
    practical_day_names: list[str]
    theory_day_names: list[str]
    lecture_only_mornings: int = 0
    lecture_morning_day_names: list[str] = Field(default_factory=list)
    morning_practical_day_names: list[str] = Field(default_factory=list)
    max_daily_practical_slots: int = 0
    daily_practical_slots: dict[str, int] = Field(default_factory=dict)
    practical_hours_scheduled: int
    theory_hours_scheduled: int
    daily_occupied_periods: dict[str, int]
    daily_theory_periods: dict[str, int]
    daily_practical_periods: dict[str, int]
    daily_gap_periods: dict[str, int]
    morning_p1_p2_practical_days: int
    unscheduled_hours: int
    preferred_two_day_achieved: bool
    practical_distribution_note: str


class SolverOutput(BaseModel):
    status: str  # OPTIMAL | FEASIBLE | PARTIAL | INFEASIBLE
    objective_score: float
    solve_time_ms: int
    total_required_hours: int
    total_scheduled_hours: int
    total_unscheduled_hours: int
    sessions: list[SolverSessionSnapshot]
    unscheduled: list[SolverUnscheduledItem]
    occupancy: OccupancyMetricsSummary
    weekly_summary: list[DivisionWeeklySummary] = Field(default_factory=list)
    cross_check: CrossCheckReport
    diff_from_baseline: list[SessionDiffItem] = Field(default_factory=list)
