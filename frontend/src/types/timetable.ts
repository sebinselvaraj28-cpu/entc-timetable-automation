export interface AuthUser {
  username: string;
  full_name: string;
  role: "ADMIN" | string;
  faculty_id?: number | null;
}

export interface PeriodHeader {
  period_no: number;
  label?: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  slot_category: string;
  is_schedulable: boolean;
  time_range_24h?: string;
  time_range_12h?: string;
}

export interface BreakConfig {
  id: string;
  label: string;
  after_period: number;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  time_range_24h?: string;
  time_range_12h?: string;
  color?: string;
}

export interface P7Config {
  mode: "30m" | "45m" | "CUSTOM" | string;
  duration_minutes: number;
  start_time: string;
  end_time: string;
  time_range_24h?: string;
  time_range_12h?: string;
  entire_p7_locked?: boolean;
}

export interface ScheduledSessionItem {
  id: number;
  requirement_id: number | null;
  faculty_id: number | null;
  secondary_faculty_id: number | null;
  display_faculty_code: string;
  faculty_color_hex?: string;
  attribution_status: string;
  subject_id: number | null;
  subject_name: string;
  subject_short_name: string;
  division_id: number;
  division_name: string;
  practical_group_id: number | null;
  practical_group_name: string | null;
  room_id: number;
  room_code: string;
  day_of_week: number;
  day_name: string;
  start_period: number;
  duration_periods: number;
  session_type: string;
  is_locked: boolean;
  is_provisional: boolean;
  batch_scheduling_mode?: "COORDINATED" | "INDEPENDENT" | string;
  sync_group_id?: string | null;
  split_group_id?: string | null;
  split_part_index?: number | null;
  notes?: string;
  custom_label?: string | null;
  label: string;
}

export interface DivisionInfo {
  id: number;
  name: string;
  year_level: string;
  home_room_code: string | null;
}

export interface FacultyInfo {
  id: number;
  code: string;
  full_name: string;
  color_hex?: string;
}

export interface RoomSlotBlockItem {
  day_of_week: number;
  period_no: number;
  reason?: string;
}

export interface RoomInfo {
  id: number;
  code: string;
  name: string;
  room_type: string;
  capacity: number | null;
  floor?: string | null;
  active?: boolean;
  home_division_name?: string;
  notes?: string;
  blocked_slots?: RoomSlotBlockItem[];
}

export interface RoomAvailabilityAllocation {
  session_id: number | null;
  division_name: string;
  subject_name: string;
  subject_short_name: string;
  faculty_code: string;
  faculty_name: string;
  session_type: string;
  practical_group_name: string;
  is_locked: boolean;
}

export interface RoomAvailabilityItem {
  room_id: number;
  room_code: string;
  room_name: string;
  room_type: string;
  capacity: number | null;
  home_division_name: string;
  available: boolean;
  status: "FREE" | "OCCUPIED" | "RESTRICTED" | string;
  is_locked: boolean;
  existing_allocations: RoomAvailabilityAllocation[];
}

export interface RoomAvailabilityResponse {
  version_id: number;
  day_of_week: number;
  period_no: number;
  duration_periods: number;
  free_rooms: RoomAvailabilityItem[];
  occupied_or_restricted_rooms: RoomAvailabilityItem[];
  rooms: RoomAvailabilityItem[];
}

export interface P7Activity {
  id?: number | null;
  activity_id?: number | null;
  session_id?: number | null;
  division_id: number;
  division_name: string;
  day_of_week: number;
  day_name: string;
  title: string;
  subject_id?: number | null;
  subject_code?: string | null;
  faculty_id?: number | null;
  faculty_code?: string | null;
  practical_group_id?: number | null;
  practical_group_name?: string | null;
  room_id?: number | null;
  room_code?: string | null;
  duration_minutes?: number;
  is_locked?: boolean;
  individual_locked?: boolean;
  custom_label?: string | null;
  notes?: string;
}

export interface SubjectHoursReportRow {
  requirement_id: number;
  division_name: string;
  subject_code: string;
  subject_name: string;
  faculty_display: string;
  session_type: string;
  target_groups: string;
  approved_load_hours: number;
  scheduled_hours: number;
  remaining_hours: number;
  syllabus_hours: number | null;
  syllabus_diff_flag: boolean;
  syllabus_diff_note: string;
  attribution_status: string;
  status: "DRAFT" | "PIPELINE" | "APPROVED" | "PUBLISHED" | "EXPERIMENTAL" | "ARCHIVED" | string;
}

export interface UnscheduledRow {
  requirement_id: number;
  division_name: string;
  subject_name: string;
  faculty_display: string;
  session_type: string;
  target_group_labels: string;
  required_hours: number;
  scheduled_hours: number;
  remaining_hours: number;
  status: "DRAFT" | "PIPELINE" | "APPROVED" | "PUBLISHED" | "EXPERIMENTAL" | "ARCHIVED" | string;
  reason: string;
}

export interface FacultyMetric {
  faculty_id: number;
  code: string;
  full_name: string;
  scheduled_teaching_hours: number;
  required_teaching_hours: number;
  slot_occupancy_hours: number;
  project_seminar_hours: number;
  external_reserved_hours: number;
  total_workload_hours: number;
  reported_teaching_hours: number;
}

export interface DivisionMetric {
  division_id: number;
  division_name: string;
  required_hours: number;
  scheduled_hours: number;
  unscheduled_hours: number;
  theory_hours: number;
  practical_occupancy_hours: number;
  status: "DRAFT" | "PIPELINE" | "APPROVED" | "PUBLISHED" | "EXPERIMENTAL" | "ARCHIVED" | string;
}

export interface GroupMetric {
  group_id: number;
  division_name: string;
  group_name: string;
  group_type: string;
  required_hours: number;
  scheduled_hours: number;
}

export interface RoomMetric {
  room_id: number;
  room_code: string;
  room_type: string;
  scheduled_hours: number;
  available_hours: number;
  utilization_pct: number;
}

export interface VersionSummary {
  id: number;
  version_number: number;
  name: string;
  status: "DRAFT" | "PIPELINE" | "APPROVED" | "PUBLISHED" | "EXPERIMENTAL" | "ARCHIVED" | string;
  version_type?: "STANDARD" | "EXPERIMENTAL" | "MANUAL" | "IMPORTED" | string;
  is_approved?: boolean;
  parent_version_id?: number | null;
  solver_status: string;
  solve_time_ms: number | null;
  total_required_hours: number;
  total_scheduled_hours: number;
  total_unscheduled_hours: number;
  hard_conflicts_count: number;
  created_by: string;
  created_at: string | null;
}

export interface DivisionWeeklySummary {
  division_id: number;
  division_name: string;
  practical_focused_days: number;
  theory_focused_days: number;
  mixed_days: number;
  practical_day_names: string[];
  theory_day_names: string[];
  lecture_only_mornings?: number;
  lecture_morning_day_names?: string[];
  morning_practical_day_names?: string[];
  max_daily_practical_slots?: number;
  daily_practical_slots?: Record<string, number>;
  practical_hours_scheduled: number;
  theory_hours_scheduled: number;
  daily_occupied_periods: Record<string, number>;
  daily_theory_periods: Record<string, number>;
  daily_practical_periods: Record<string, number>;
  daily_gap_periods: Record<string, number>;
  morning_p1_p2_practical_days: number;
  unscheduled_hours: number;
  preferred_two_day_achieved: boolean;
  practical_distribution_note: string;
}

export interface ValidationNotification {
  id: string;
  severity: "GREEN" | "YELLOW" | "RED" | string;
  rule_code: string;
  title: string;
  division_name: string;
  day_of_week: number | null;
  day_name: string;
  start_period: number | null;
  subject_name: string;
  faculty_code: string;
  room_code: string;
  explanation: string;
  suggested_fix: string;
  affected_session_ids: number[];
}

export interface CascadeAlternative {
  day_of_week: number;
  day_name: string;
  start_period: number;
  mode: "DIRECT" | "CASCADE" | string;
  moved_count: number;
  summary: string;
}

export interface MoveValidationResult {
  status: "GREEN" | "YELLOW" | "RED" | string;
  category?: "DIRECT_VALID" | "CASCADE_REQUIRED" | "IMPOSSIBLE" | string;
  allowed: boolean;
  requires_cascade?: boolean;
  health: "VALID" | "WARNINGS" | "INVALID" | string;
  summary_message: string;
  notifications: ValidationNotification[];
  hard_errors: ValidationNotification[];
  warnings: ValidationNotification[];
  affected_session_ids: number[];
  cascade_diff?: SessionDiffItem[];
  cascade_moved_count?: number;
  alternatives?: CascadeAlternative[];
  pre_existing_conflicts?: ValidationNotification[];
  newly_introduced_conflicts?: ValidationNotification[];
  resolved_conflicts?: ValidationNotification[];
}

export interface CommandHistoryEntry {
  id: number;
  action_type: string;
  summary: string;
  is_undone: boolean;
  actor_username: string;
  created_at: string | null;
}

export interface SessionDiffItem {
  change_type: "ADDED" | "REMOVED" | "MOVED" | "UNCHANGED" | string;
  subject_name: string;
  division_name: string;
  practical_group_name?: string | null;
  faculty_display: string;
  from_slot?: string | null;
  to_slot?: string | null;
  session_id?: number | null;
}

export interface ScopedRegeneratePreview {
  feasible: boolean;
  scope: "GLOBAL" | "CLASS" | "AREA" | string;
  base_version_id?: number;
  candidate_version_id: number | null;
  candidate_version_number?: number;
  solver_status?: string;
  solve_time_ms?: number;
  locked_unchanged_count: number;
  used_cross_class_relaxation: boolean;
  diff_from_baseline: SessionDiffItem[];
  cross_class_changes: SessionDiffItem[];
  conflicts?: string[];
  unscheduled?: UnscheduledRow[];
  cross_check?: VersionProjection["cross_check"];
  weekly_summary?: DivisionWeeklySummary[];
}

export interface VersionCompareResponse {
  from_version: { id: number; version_number: number; name: string };
  to_version: { id: number; version_number: number; name: string };
  diff: SessionDiffItem[];
}

export interface FacultyAbsenceItem {
  id: number;
  absence_type: "ABSENT_DAY" | "ABSENT_SLOTS" | "ABSENT_RANGE" | string;
  day_of_week: number | null;
  day_name: string;
  period_no: number | null;
  start_date?: string | null;
  end_date?: string | null;
  reason: string;
}

export interface FacultyManagementProfile {
  id: number;
  code: string;
  full_name: string;
  color_hex: string;
  weekly_teaching_hours: number;
  distinct_slot_hours: number;
  project_seminar_hours: number;
  daily_hours: Record<string, number>;
  lecture_count: number;
  practical_count: number;
  assigned_classes: string[];
  assigned_labs: string[];
  available_periods_count: number;
  available_slots: { day_of_week: number; day_name: string; period_no: number }[];
  unallocated_availability_hours: number;
  max_consecutive_hours: number;
  absences: FacultyAbsenceItem[];
  workload_flags: string[];
  thresholds: { daily: number; weekly: number; consecutive: number };
}

export interface SubstitutionCandidate {
  faculty_id: number;
  code: string;
  full_name: string;
  color_hex: string;
  current_weekly_hours: number;
  eligibility_label: string;
  validation_status: "GREEN" | "YELLOW" | string;
  warnings: string[];
  rank_score: number;
}

export interface AffectedAbsenceSession {
  session_id: number;
  division_name: string;
  subject_name: string;
  subject_short_name: string;
  session_type: string;
  practical_group_name: string | null;
  day_name: string;
  start_period: number;
  duration_periods: number;
  room_code: string;
  is_locked: boolean;
  candidates: SubstitutionCandidate[];
}

export interface SubstitutionReportRow {
  id: number;
  version_id: number;
  absence_id: number | null;
  session_id: number | null;
  original_faculty: string;
  original_code: string;
  replacement_faculty: string;
  replacement_code: string;
  day_name: string;
  start_period: number;
  status: "DRAFT" | "PIPELINE" | "APPROVED" | "PUBLISHED" | "EXPERIMENTAL" | "ARCHIVED" | string;
  notes: string;
  created_at: string | null;
}

export interface WorkloadThresholds {
  max_daily_hours: number;
  max_weekly_hours: number;
  max_consecutive_hours: number;
  allow_yellow_warnings: boolean;
}

export interface FacultyManagementResponse {
  thresholds: WorkloadThresholds;
  profiles: FacultyManagementProfile[];
  substitutions: SubstitutionReportRow[];
}

export interface LabSlotHeatCell {
  day_of_week: number;
  day_name: string;
  period_no: number;
  occupied: boolean;
  division_name: string;
  group_name: string;
  subject_short_name: string;
  faculty_code: string;
}

export interface LabUtilizationRoom {
  room_id: number;
  room_code: string;
  room_name: string;
  occupied_hours: number;
  available_hours: number;
  unused_hours: number;
  utilization_pct: number;
  daily_occupied_hours: Record<string, number>;
  daily_utilization_pct: Record<string, number>;
  heatmap: LabSlotHeatCell[];
}

export interface LabUtilizationSummary {
  target_utilization_pct: number;
  working_hours_per_day: number;
  total_available_hours: number;
  occupied_hours: number;
  unused_hours: number;
  overall_utilization_pct: number;
  max_feasible_utilization_pct: number;
  target_achieved: boolean;
  advisory_note: string;
  labs: LabUtilizationRoom[];
}

export interface RoomCellSessionDetail {
  session_id: number | null;
  division_id: number;
  division_name: string;
  subject_id: number | null;
  subject_name: string;
  subject_short_name: string;
  faculty_id: number | null;
  faculty_code: string;
  faculty_name: string;
  practical_group_name: string;
  session_type: string;
  is_locked: boolean;
  usage_category: string;
  usage_classification: string;
}

export interface RoomSlotHeatCell {
  day_of_week: number;
  day_name: string;
  day_label: string;
  period_no: number;
  start_time: string;
  end_time: string;
  time_range_label: string;
  duration_minutes: number;
  available_hours: number;
  occupied_hours: number;
  free_hours: number;
  utilization_pct: number;
  occupied: boolean;
  is_available: boolean;
  is_p7: boolean;
  is_locked: boolean;
  has_conflict: boolean;
  session_type: string;
  usage_category: string;
  usage_classification: string;
  division_name: string;
  subject_name: string;
  subject_short_name: string;
  faculty_code: string;
  faculty_name: string;
  batch_name: string;
  p7_activity_title: string;
  session_ids: number[];
  sessions: RoomCellSessionDetail[];
}

export interface RoomDayUtilization {
  day_of_week: number;
  day_name: string;
  day_label: string;
  available_hours: number;
  occupied_hours: number;
  free_hours: number;
  utilization_pct: number;
  lecture_hours: number;
  practical_hours: number;
  classroom_practical_hours: number;
  free_periods_count: number;
  occupied_periods_count: number;
  free_period_nos: number[];
}

export interface RoomFreeSlot {
  day_of_week: number;
  day_name: string;
  day_label?: string;
  period_no: number;
  duration_minutes: number;
  start_time?: string;
  end_time?: string;
  time_range_label?: string;
  p7_activity_title?: string;
}

export interface RoomUtilizationRoom {
  room_id: number;
  room_code: string;
  room_name: string;
  room_type: string;
  capacity: number | null;
  floor: string | null;
  home_division_name: string;
  active: boolean;
  blocked_slots_count: number;
  available_hours: number;
  occupied_hours: number;
  free_hours: number;
  utilization_pct: number;
  lecture_hours: number;
  practical_hours: number;
  classroom_practical_hours: number;
  free_periods_count: number;
  occupied_periods_count: number;
  free_slots: RoomFreeSlot[];
  heaviest_days: string[];
  lightest_days: string[];
  daily_summary: RoomDayUtilization[];
  daily_occupied_hours: Record<string, number>;
  daily_utilization_pct: Record<string, number>;
  heatmap: RoomSlotHeatCell[];
}

export interface RoomUtilizationSummary {
  p7_duration_minutes: number;
  working_days_count: number;
  working_periods_per_day: number;
  hours_per_room_week: number;
  excluded_breaks: {
    id?: string;
    label: string;
    after_period?: number;
    start_time?: string;
    end_time?: string;
    duration_minutes?: number;
    time_range_12h?: string;
  }[];
  total_rooms: number;
  classroom_count: number;
  lab_count: number;
  other_room_count: number;
  total_available_hours: number;
  occupied_hours: number;
  free_hours: number;
  overall_utilization_pct: number;
  classroom_available_hours: number;
  classroom_occupied_hours: number;
  classroom_utilization_pct: number;
  lab_available_hours: number;
  lab_occupied_hours: number;
  lab_utilization_pct: number;
  total_lecture_hours: number;
  total_practical_hours: number;
  classroom_practical_hours: number;
  total_free_periods: number;
  highest_utilized_rooms: string[];
  lowest_utilized_rooms: string[];
  most_free_periods_rooms: string[];
  rooms_with_classroom_practicals: string[];
  rooms: RoomUtilizationRoom[];
}

export interface VersionImpactSummary {
  from_version: { id: number; version_number: number; name: string; status: string; version_type: string };
  to_version: { id: number; version_number: number; name: string; status: string; version_type: string };
  changed_count: number;
  unchanged_count: number;
  locked_count: number;
  affected_classes: string[];
  lab_changes_count: number;
  faculty_changes_count: number;
  utilization_diff: {
    from_overall_pct: number;
    to_overall_pct: number;
    delta_pct: number;
    target_pct: number;
    max_feasible_pct: number;
    per_lab: {
      room_code: string;
      from_pct: number;
      to_pct: number;
      delta_pct: number;
      from_hours: number;
      to_hours: number;
    }[];
  };
  diff: SessionDiffItem[];
}

export interface AdvancedTestGenerateResponse {
  feasible: boolean;
  test_version_id: number | null;
  test_version_number?: number;
  parent_version_id?: number;
  solver_status?: string;
  solve_time_ms?: number;
  conflicts?: string[];
  cross_check: VersionProjection["cross_check"];
  impact?: VersionImpactSummary;
}

export interface InstitutionMeta {
  department: string;
  college: string;
  academic_year: string;
  semester_label: string;
  semester_line: string;
  rev: string;
  wef_date: string;
  tt_incharge: string;
  hod: string;
  dean_academics: string;
}

export interface VersionProjection {
  version: VersionSummary;
  institution_meta?: InstitutionMeta;
  periods: PeriodHeader[];
  breaks?: BreakConfig[];
  p7_config?: P7Config;
  days: string[];
  divisions: DivisionInfo[];
  subjects?: { id: number; code: string; short_name: string; name: string }[];
  faculty: FacultyInfo[];
  labs: { id: number; code: string; name: string }[];
  rooms: RoomInfo[];
  sessions: ScheduledSessionItem[];
  p7_activities: P7Activity[];
  subject_hours_report: SubjectHoursReportRow[];
  unscheduled_report: UnscheduledRow[];
  occupancy: {
    faculty_metrics: FacultyMetric[];
    division_metrics: DivisionMetric[];
    group_metrics: GroupMetric[];
    room_metrics: RoomMetric[];
    lab_utilization?: LabUtilizationSummary | null;
    room_utilization?: RoomUtilizationSummary | null;
  };
  weekly_summary?: DivisionWeeklySummary[];
  cross_check: {
    checks: Record<string, boolean>;
    hard_conflicts: string[];
    warnings: string[];
    passed: boolean;
    health?: "VALID" | "WARNINGS" | "INVALID" | string;
    notifications?: ValidationNotification[];
  };
  history?: {
    can_undo: boolean;
    can_redo: boolean;
    entries: CommandHistoryEntry[];
  };
}

export interface ConstraintPolicy {
  enforce_faculty_clash: boolean;
  enforce_lab_clash: boolean;
  enforce_classroom_clash: boolean;
  enforce_locked_blocks: boolean;
  enforce_max_2_practical_slots: boolean;
  enforce_min_3_lecture_mornings: boolean;
  enforce_classroom_only_theory: boolean;
  enforce_lab_only_practical: boolean;
  enforce_p7_outside_syllabus: boolean;
  morning_periods: number[];
}

export interface VerificationRow {
  row_key: string;
  division_name: string;
  division_id: number | null;
  subject_id: number | null;
  subject_code: string;
  subject_name: string;
  short_name: string;
  requirement_ids: number[];
  faculty_code: string;
  handmade_faculty: string;
  generated_faculty: string;
  lec_hours: number;
  pr_hours: number;
  handmade_lec_hours: number;
  handmade_lec_p7: number;
  handmade_pr_hours: number;
  handmade_batches: number;
  generated_lec_hours: number;
  generated_pr_hours: number;
  generated_batches: number;
  db_lec_hours: number | null;
  db_pr_hours: number | null;
  lab_preferences: string;
  preferred_room_ids: number[];
  in_handmade: boolean;
  in_generated: boolean;
  in_handmade_legend: boolean;
  classification: "CONFIRMED" | "INFERRED" | "MISSING" | "CONFLICTING" | string;
  status: "CONFIRMED" | "PENDING" | string;
  notes: string;
}

export interface DivisionCapacityRow {
  division_id: number;
  division_name: string;
  lecture_hours: number;
  practical_class_hours: number;
  practical_batch_hours: number;
  total_class_hours: number;
  capacity_hours: number;
  remaining_capacity_hours: number;
  exceeds_capacity: boolean;
}

export interface CapacityImpact {
  divisions: DivisionCapacityRow[];
  overflow_warnings: string[];
  has_capacity_overflow: boolean;
  total_lab_batch_hours: number;
  total_lab_capacity_hours: number;
  active_faculty_count: number;
  total_teaching_hours: number;
}

export interface CurriculumVerificationState {
  verification: {
    status: "APPROVED" | "PENDING_REVIEW" | string;
    approved_by?: string | null;
    approved_at?: string | null;
    notes?: string;
  };
  constraint_policy: ConstraintPolicy;
  rows: VerificationRow[];
  summary: {
    total: number;
    confirmed: number;
    pending: number;
    missing: number;
    conflicting: number;
  };
  capacity_impact: CapacityImpact;
}

export interface SubjectManagerItem {
  id: number;
  code: string;
  name: string;
  short_name: string;
  year_level: string;
  category: string;
  subject_kind: string;
  is_compulsory: boolean;
  is_archived: boolean;
  preferred_periods: number[];
  eligible_labs: { room_id: number; room_code: string; priority_rank: number }[];
  notes: string;
  requirements: {
    id: number;
    division_id: number | null;
    division_name: string;
    faculty_id: number | null;
    faculty_code: string;
    faculty_name: string;
    session_type: string;
    weekly_hours: number;
    block_size: number;
    batches: string;
    active: boolean;
    source_type: string;
  }[];
}

export interface BuilderPaletteItem {
  palette_key: string;
  requirement_id: number | null;
  sibling_requirement_ids: number[];
  division_id: number | null;
  division_name: string;
  subject_id: number | null;
  subject_code: string;
  subject_name: string;
  subject_short_name: string;
  session_type: string;
  category: string;
  faculty_id: number | null;
  faculty_code: string;
  block_size: number;
  batches: string[];
  practical_group_id?: number | null;
  practical_group_name?: string;
  batch_scheduling_mode?: "COORDINATED" | "INDEPENDENT" | string;
  place_coordinated_default?: boolean;
  required_hours: number;
  allocated_hours: number;
  remaining_hours: number;
  total_batch_required_hours?: number;
  total_batch_allocated_hours?: number;
  completed: boolean;
  over_allocated: boolean;
  preferred_periods: number[];
}

export interface BuilderPaletteResponse {
  categories: Record<string, BuilderPaletteItem[]>;
  capacity_impact: CapacityImpact;
}

export interface HandmadeImportPreview {
  preview_id: string;
  filename: string;
  sheets: { sheet_name: string; entry_count: number }[];
  stats: {
    total_blocks: number;
    p1_6_blocks: number;
    p7_blocks: number;
    unmapped_count: number;
  };
  mappings: {
    raw_abbr: string;
    sample_division: string;
    year_level: string;
    kind: string;
    in_legend: boolean;
    suggested_subject_id: number | null;
    suggested_subject_name: string;
    suggested_short_name: string;
    match_status: string;
    occurrences: number;
  }[];
  preview_sessions: ScheduledSessionItem[];
  validation: VersionProjection["cross_check"];
  preserved_arrangement: boolean;
}

export interface ExportSectionPreferences {
  include_subject_legend: boolean;
  include_faculty_legend: boolean;
  include_faculty_summary: boolean;
  include_tt_incharge_sig: boolean;
  include_hod_sig: boolean;
  include_dean_sig: boolean;
}

export interface ExportPreviewResponse {
  sheet_heading: string;
  context_col_header: string;
  meta: {
    department: string;
    semester_line: string;
    college: string;
    rev: string;
    wef: string;
    tt_incharge: string;
    hod: string;
    dean_academics: string;
  };
  columns: Array<
    | {
        kind: "PERIOD";
        period_no: number;
        start_time: string;
        end_time: string;
        duration_minutes: number;
        header: string;
      }
    | {
        kind: "BREAK";
        after_period: number;
        label: string;
      }
  >;
  rows: Array<{
    day_name: string;
    context_label: string;
    cells: Record<string, string>;
  }>;
  options: ExportSectionPreferences;
  subject_legend: { code: string; name: string }[];
  faculty_legend: { code: string; name: string }[];
  faculty_summary: { label: string; detail: string }[];
  signatures: { title: string; name: string }[];
}
