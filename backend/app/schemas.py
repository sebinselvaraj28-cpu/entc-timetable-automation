"""Pydantic API request and response schemas."""
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    full_name: str
    role: str
    faculty_id: int | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class CorrectionUpdateRequest(BaseModel):
    status: str  # APPROVED | PENDING_VERIFICATION | REJECTED
    interpreted_summary: str | None = None
    notes: str | None = None


class MarathiAttributionRequest(BaseModel):
    mode: str  # PROVISIONAL_BOTH | VMJ_ONLY | PG_ONLY
    notes: str = ""


class RequirementHoursUpdateRequest(BaseModel):
    weekly_hours: int
    reason: str = "Semester workload revision"
    reschedule_mode: str = "INCREMENTAL"  # INCREMENTAL | FULL
    lock_existing: bool = True


class RoomSlotBlockItem(BaseModel):
    day_of_week: int
    period_no: int
    reason: str = "Configured unavailable"


class RoomUpdateRequest(BaseModel):
    capacity: int | None = None
    active: bool | None = None
    notes: str | None = None


class RoomAvailabilityUpdateRequest(BaseModel):
    blocked_slots: list[RoomSlotBlockItem] = Field(default_factory=list)


class RoomPreferenceCreateRequest(BaseModel):
    subject_id: int
    room_id: int
    priority_rank: int = 1
    is_required: bool = False
    notes: str = ""


class PracticalGroupCreateRequest(BaseModel):
    division_id: int
    subject_id: int | None = None
    name: str
    group_type: str = "OPERATIONAL_GROUP"
    student_count: int | None = None
    is_provisional: bool = True
    notes: str = ""


class PracticalGroupUpdateRequest(BaseModel):
    name: str | None = None
    student_count: int | None = None
    is_provisional: bool | None = None
    active: bool | None = None
    notes: str | None = None


class FacultyCommitmentCreateRequest(BaseModel):
    faculty_id: int
    title: str
    commitment_type: str  # BLOCKED_SLOT | EXTERNAL_HOURS | UNAVAILABLE_DAY
    day_of_week: int | None = None
    period_no: int | None = None
    weekly_hours: int = 0
    notes: str = ""


class SpecialActivityUpdateRequest(BaseModel):
    title: str
    notes: str = ""
    subject_id: int | None = None
    faculty_id: int | None = None
    practical_group_id: int | None = None
    room_id: int | None = None
    duration_minutes: int | None = None
    is_locked: bool | None = None


class P7ConfigUpdateRequest(BaseModel):
    mode: str = "45m"  # 30m | 45m | CUSTOM
    start_time: str = "15:45"
    end_time: str | None = None
    duration_minutes: int | None = None
    version_id: int | None = None
    auto_resolve_unlocked: bool = True
    dry_run: bool = False


class P7EntireLockRequest(BaseModel):
    locked: bool = True
    version_id: int | None = None
    sync_sessions: bool = True


class P7BlockLockRequest(BaseModel):
    division_id: int
    day_of_week: int
    locked: bool = True


class P7BlockReplaceRequest(BaseModel):
    division_id: int
    day_of_week: int
    replacement_kind: str = "ACTIVITY"  # SUBJECT | ACTIVITY
    kind: str | None = None  # backward-compatible alias
    requirement_id: int | None = None
    subject_id: int | None = None
    activity_title: str | None = None
    custom_label: str | None = None  # backward-compatible alias
    faculty_id: int | None = None
    display_faculty_code: str | None = None
    practical_group_id: int | None = None
    room_id: int | None = None
    session_type: str | None = None
    duration_minutes: int | None = None
    lock_after_replace: bool = False
    dry_run: bool = False


class GenerateScheduleRequest(BaseModel):
    name: str = "Generated Master Timetable"
    base_version_id: int | None = None
    publish: bool = False
    random_seed: int = 42
    max_time_seconds: int = 30
    perturbation_penalty: int = 0
    distribute_practicals: bool = True


class SessionEditRequest(BaseModel):
    day_of_week: int | None = None
    start_period: int | None = None
    room_id: int | None = None
    faculty_id: int | None = None
    display_faculty_code: str | None = None
    is_locked: bool | None = None
    notes: str | None = None


class SessionCreateRequest(BaseModel):
    requirement_id: int | None = None
    faculty_id: int | None = None
    secondary_faculty_id: int | None = None
    display_faculty_code: str
    subject_id: int
    division_id: int
    practical_group_id: int | None = None
    room_id: int
    day_of_week: int
    start_period: int
    duration_periods: int = 1
    session_type: str = "THEORY"
    is_locked: bool = True
    is_provisional: bool = False
    notes: str = ""


class ChangeRequestDecision(BaseModel):
    action: str  # APPLY | REJECT
    reason: str = ""


class UploadApplyRequest(BaseModel):
    filename: str
    rows: list[dict] = Field(default_factory=list)
    notes: str = ""


class MoveSessionRequest(BaseModel):
    session_id: int
    day_of_week: int | None = None
    start_period: int | None = None
    room_id: int | None = None
    faculty_id: int | None = None
    display_faculty_code: str | None = None
    move_coordinated: bool = True
    allow_cascade: bool = False
    dry_run: bool = False


class ResolveConflictRequest(BaseModel):
    session_ids: list[int] = Field(default_factory=list)
    rule_code: str | None = None
    day_of_week: int | None = None
    start_period: int | None = None
    room_code: str | None = None
    dry_run: bool = False


class SplitPracticalRequest(BaseModel):
    session_id: int
    part1_day: int
    part1_period: int
    part2_day: int
    part2_period: int
    part1_room_id: int | None = None
    part2_room_id: int | None = None
    split_coordinated: bool = True
    dry_run: bool = False


class MergePracticalRequest(BaseModel):
    split_group_id: str
    target_day: int | None = None
    target_start_period: int = 1
    target_room_id: int | None = None
    merge_coordinated: bool = True
    dry_run: bool = False


class BatchLockRequest(BaseModel):
    session_ids: list[int]
    locked: bool = True
    include_coordinated: bool = True


class ScopedRegenerateRequest(BaseModel):
    scope: str = "CLASS"  # GLOBAL | CLASS | AREA
    name: str = ""
    target_division_id: int | None = None
    filter_division_id: int | None = None
    filter_day_of_week: int | None = None
    filter_faculty_id: int | None = None
    filter_room_id: int | None = None
    allow_cross_class_resolution: bool = True
    random_seed: int = 42
    max_time_seconds: int = 25


class FacultyAbsenceCreateRequest(BaseModel):
    faculty_id: int
    absence_type: str = "ABSENT_DAY"  # ABSENT_DAY | ABSENT_SLOTS | ABSENT_RANGE
    day_of_week: int | None = None
    period_no: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    reason: str = ""


class SubstitutionPair(BaseModel):
    session_id: int
    replacement_faculty_id: int


class FacultySubstitutionApplyRequest(BaseModel):
    absence_id: int | None = None
    assignments: list[SubstitutionPair]
    allow_locked: bool = False
    notes: str = ""


class WorkloadThresholdUpdateRequest(BaseModel):
    max_daily_hours: int = 4
    max_weekly_hours: int = 20
    max_consecutive_hours: int = 3
    allow_yellow_warnings: bool = True


class FacultyUpdateRequest(BaseModel):
    color_hex: str | None = None
    max_daily_hours: int | None = None
    max_weekly_hours: int | None = None
    max_consecutive_hours: int | None = None


class LabUtilizationConfigUpdateRequest(BaseModel):
    target_utilization_pct: float = 50.0
    working_hours_per_day: int = 6


class ExportSignatoriesUpdateRequest(BaseModel):
    tt_incharge: str = ""
    hod: str = ""
    dean_academics: str = ""
    wef_date: str = ""


class ExportSectionPreferencesRequest(BaseModel):
    include_subject_legend: bool = True
    include_faculty_legend: bool = True
    include_faculty_summary: bool = True
    include_tt_incharge_sig: bool = False
    include_hod_sig: bool = False
    include_dean_sig: bool = False


class AdvancedTestGenerateRequest(BaseModel):
    base_version_id: int | None = None
    mode: str = "OVERWRITE"  # OVERWRITE | EXPLORE
    name: str = ""
    optimize_lab_utilization: bool = True
    target_lab_utilization_pct: float = 50.0
    balance_faculty_workload: bool = True
    minimize_changes: bool = False
    random_seed: int = 101
    max_time_seconds: int = 30


class ConstraintPolicyUpdateRequest(BaseModel):
    enforce_faculty_clash: bool = True
    enforce_lab_clash: bool = True
    enforce_classroom_clash: bool = True
    enforce_locked_blocks: bool = True
    enforce_max_2_practical_slots: bool = True
    enforce_min_3_lecture_mornings: bool = True
    enforce_classroom_only_theory: bool = True
    enforce_lab_only_practical: bool = False
    enforce_p7_outside_syllabus: bool = True
    morning_periods: list[int] = Field(default_factory=lambda: [1, 2])


class VerificationRowUpdateRequest(BaseModel):
    faculty_code: str | None = None
    faculty_id: int | None = None
    lec_hours: int | None = None
    pr_hours: int | None = None
    preferred_room_ids: list[int] | None = None
    status: str | None = None
    notes: str | None = None
    activate_in_curriculum: bool | None = None


class VerificationApproveRequest(BaseModel):
    row_keys: list[str] = Field(default_factory=list)  # empty => approve entire dataset
    constraint_policy: ConstraintPolicyUpdateRequest | None = None
    notes: str = ""


class SubjectDivisionAssignment(BaseModel):
    division_id: int
    faculty_id: int | None = None
    secondary_faculty_id: int | None = None
    display_faculty_code: str = "NONE"
    lec_hours: int = 0
    pr_hours: int = 0
    tut_hours: int = 0
    pr_block_size: int = 2
    batch_names: list[str] = Field(default_factory=list)
    preferred_periods: list[int] = Field(default_factory=list)
    notes: str = ""


class SubjectCreateRequest(BaseModel):
    code: str
    name: str
    short_name: str
    year_level: str = "SE"
    subject_kind: str = "THEORY"  # THEORY | PRACTICAL | TUTORIAL | TRAINING | ACTIVITY | SPECIAL
    category: str = "COMPULSORY"
    batch_scheduling_mode: str = "COORDINATED"  # COORDINATED | INDEPENDENT
    is_compulsory: bool = True
    preferred_periods: list[int] = Field(default_factory=list)
    eligible_room_ids: list[int] = Field(default_factory=list)
    notes: str = ""
    assignments: list[SubjectDivisionAssignment] = Field(default_factory=list)


class SubjectUpdateRequest(BaseModel):
    name: str | None = None
    short_name: str | None = None
    year_level: str | None = None
    subject_kind: str | None = None
    category: str | None = None
    batch_scheduling_mode: str | None = None
    is_compulsory: bool | None = None
    preferred_periods: list[int] | None = None
    eligible_room_ids: list[int] | None = None
    notes: str | None = None
    assignments: list[SubjectDivisionAssignment] | None = None


class BlankVersionCreateRequest(BaseModel):
    name: str = "Manual Timetable Draft"
    notes: str = ""


class DuplicateVersionRequest(BaseModel):
    name: str = ""


class RenameVersionRequest(BaseModel):
    name: str


class SaveDraftRequest(BaseModel):
    name: str | None = None
    notes: str | None = None


class PublishVersionRequest(BaseModel):
    confirm: bool = True
    notes: str = ""


class PlacePaletteBlockRequest(BaseModel):
    requirement_id: int | None = None
    division_id: int
    subject_id: int | None = None
    session_type: str = "THEORY"  # THEORY | PRACTICAL | TUTORIAL | TRAINING | ACTIVITY | SPECIAL | PROJECT
    custom_label: str | None = None
    target_day: int
    target_period: int
    duration_periods: int | None = None
    room_id: int | None = None
    faculty_id: int | None = None
    display_faculty_code: str | None = None
    practical_group_id: int | None = None
    place_coordinated: bool = True
    split_mode: str = "FULL"  # FULL | SPLIT_PART1 | SPLIT_PART2
    split_group_id: str | None = None
    part2_day: int | None = None
    part2_period: int | None = None
    allow_p7: bool = False
    is_locked: bool = False
    confirm_over_allocation: bool = False
    dry_run: bool = False


class HandmadeImportMappingItem(BaseModel):
    raw_abbr: str
    action: str = "MAP"  # MAP | CREATE_NEW | ACTIVITY_KEEP
    subject_id: int | None = None
    new_subject_code: str | None = None
    new_subject_name: str | None = None
    new_short_name: str | None = None
    new_year_level: str = "SE"
    new_subject_kind: str = "TRAINING"


class HandmadeImportCommitRequest(BaseModel):
    preview_id: str | None = None
    version_name: str = "Imported Handmade Timetable"
    mappings: list[HandmadeImportMappingItem] = Field(default_factory=list)
    preserve_exact_arrangement: bool = True
    create_be_rotating_batches: bool = True
    publish: bool = False
