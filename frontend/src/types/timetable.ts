export type VersionStatus = "DRAFT" | "READY_FOR_REVIEW" | "PUBLISHED" | "ARCHIVED";

export type SessionType =
  | "THEORY"
  | "PRACTICAL"
  | "TUTORIAL"
  | "PROJECT"
  | "TRAINING"
  | "ACTIVITY"
  | "SPECIAL";

export interface FacultySummary {
  id: number;
  code: string;
  full_name: string;
  color_hex: string;
  max_weekly_hours: number | null;
  max_daily_hours: number | null;
  is_external: boolean;
  active: boolean;
}

export interface RoomSummary {
  id: number;
  code: string;
  name: string;
  room_type: "CLASSROOM" | "LAB" | "OTHER";
  active: boolean;
  notes: string;
}

export interface DivisionSummary {
  id: number;
  name: string;
  year_level: string;
  home_room_id: number | null;
  home_room_code: string;
}

export interface BatchGroupSummary {
  id: number;
  division_id: number;
  division_name: string;
  name: string;
  group_type: "FIXED_BATCH" | "OPERATIONAL_GROUP";
}

export interface SubjectSummary {
  id: number;
  code: string;
  name: string;
  short_name: string;
  subject_kind: string;
  is_compulsory: boolean;
  is_archived: boolean;
  batch_scheduling_mode: "COORDINATED" | "INDEPENDENT";
}

export interface AcademicLoadItem {
  id: number;
  division_id: number;
  division_name: string;
  subject_id: number;
  subject_code: string;
  subject_name: string;
  subject_short_name: string;
  faculty_id: number | null;
  faculty_code: string;
  session_type: SessionType;
  weekly_hours: number;
  block_size: number;
  group_ids: number[];
  group_names: string[];
  is_mandatory: boolean;
}

export interface ScheduledSessionItem {
  id: number;
  version_id: number;
  division_id: number;
  division_name: string;
  subject_id: number | null;
  subject_name: string;
  subject_short_name: string;
  faculty_id: number | null;
  faculty_code: string;
  faculty_color: string;
  room_id: number | null;
  room_code: string;
  practical_group_id: number | null;
  practical_group_name: string | null;
  day_of_week: number;
  start_period: number;
  duration_periods: number;
  session_type: SessionType;
  is_locked: boolean;
  sync_group_id: string | null;
  split_group_id: string | null;
  custom_label: string | null;
}

export interface PeriodSlotConfig {
  period_no: number;
  label: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  is_p7: boolean;
  is_locked: boolean;
}

export interface BreakBandConfig {
  id: string;
  label: string;
  after_period: number;
  start_time: string;
  end_time: string;
  duration_minutes: number;
}

export interface TimetableVersionSummary {
  id: number;
  name: string;
  status: VersionStatus;
  is_blank: boolean;
  created_at: string;
  published_at: string | null;
  session_count: number;
}
