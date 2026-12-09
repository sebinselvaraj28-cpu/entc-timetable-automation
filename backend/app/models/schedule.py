"""Schedule versions, scheduled sessions, unscheduled diagnostics, and change requests."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")  # DRAFT | APPROVED | PUBLISHED | EXPERIMENTAL | ARCHIVED
    version_type: Mapped[str] = mapped_column(String(20), nullable=False, default="STANDARD")  # STANDARD | EXPERIMENTAL | MANUAL | IMPORTED
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parent_version_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_versions.id", ondelete="SET NULL"), nullable=True)
    solver_status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPTIMAL")
    objective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    solve_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_required_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_scheduled_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_unscheduled_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hard_conflicts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    validation_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_by: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ScheduledSession(Base):
    __tablename__ = "scheduled_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    requirement_id: Mapped[int | None] = mapped_column(ForeignKey("teaching_requirements.id"), nullable=True)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id"), nullable=True)
    secondary_faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id"), nullable=True)
    display_faculty_code: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id"), nullable=True)
    division_id: Mapped[int] = mapped_column(ForeignKey("divisions.id"), nullable=False)
    practical_group_id: Mapped[int | None] = mapped_column(ForeignKey("practical_groups.id"), nullable=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..4
    start_period: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..6
    duration_periods: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1 or 2
    session_type: Mapped[str] = mapped_column(String(20), nullable=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_provisional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attribution_status: Mapped[str] = mapped_column(String(30), nullable=False, default="CONFIRMED")
    sync_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    split_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    split_part_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class FacultySubstitution(Base):
    __tablename__ = "faculty_substitutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    absence_id: Mapped[int | None] = mapped_column(ForeignKey("faculty_absences.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("scheduled_sessions.id", ondelete="CASCADE"), nullable=False)
    original_faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id"), nullable=False)
    replacement_faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    start_period: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="APPLIED")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(80), nullable=False, default="coordinator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ScheduleCommandHistory(Base):
    __tablename__ = "schedule_command_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    before_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    after_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_undone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False, default="coordinator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class UnscheduledRequirement(Base):
    __tablename__ = "unscheduled_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("teaching_requirements.id"), nullable=False)
    division_name: Mapped[str] = mapped_column(String(20), nullable=False)
    subject_name: Mapped[str] = mapped_column(String(160), nullable=False)
    faculty_display: Mapped[str] = mapped_column(String(80), nullable=False)
    session_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_group_labels: Mapped[str] = mapped_column(String(120), nullable=False, default="ALL")
    required_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    scheduled_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    remaining_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)  # PARTIALLY SCHEDULED | UNSCHEDULED
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class ChangeRequest(Base):
    __tablename__ = "change_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    base_version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id"), nullable=False)
    candidate_version_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_versions.id"), nullable=True)
    requirement_id: Mapped[int | None] = mapped_column(ForeignKey("teaching_requirements.id"), nullable=True)
    request_type: Mapped[str] = mapped_column(String(30), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(80), nullable=False)
    old_value_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    new_value_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    impact_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
