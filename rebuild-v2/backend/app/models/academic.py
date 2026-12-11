"""Academic domain ORM models with explicit indexes for SQLite and PostgreSQL."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AcademicTerm(Base):
    __tablename__ = "academic_terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        Index("ix_rooms_type_active", "room_type", "active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    room_type: Mapped[str] = mapped_column(String(20), nullable=False, default="CLASSROOM")  # CLASSROOM | LAB | OTHER
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Division(Base):
    __tablename__ = "divisions"
    __table_args__ = (
        UniqueConstraint("term_id", "name", name="uq_division_term_name"),
        Index("ix_divisions_term", "term_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(30), nullable=False)  # SE-A, SE-B, TE-A, TE-B, BE
    year_level: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    home_room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    student_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_combined: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    home_room: Mapped[Room | None] = relationship("Room", foreign_keys=[home_room_id])
    batches: Mapped[list[BatchGroup]] = relationship("BatchGroup", back_populates="division", cascade="all, delete-orphan")


class BatchGroup(Base):
    __tablename__ = "batch_groups"
    __table_args__ = (
        UniqueConstraint("division_id", "name", name="uq_batch_div_name"),
        Index("ix_batch_groups_division", "division_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    division_id: Mapped[int] = mapped_column(ForeignKey("divisions.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    group_type: Mapped[str] = mapped_column(String(24), nullable=False, default="FIXED_BATCH")  # FIXED_BATCH | OPERATIONAL_GROUP
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    is_provisional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    division: Mapped[Division] = relationship("Division", back_populates="batches")


class Faculty(Base):
    __tablename__ = "faculty"
    __table_args__ = (
        Index("ix_faculty_active_external", "active", "is_external"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(20), nullable=False, default="#1E3A5F")
    max_weekly_hours: Mapped[int | None] = mapped_column(Integer, nullable=True, default=20)
    max_daily_hours: Mapped[int | None] = mapped_column(Integer, nullable=True, default=4)
    max_consecutive_hours: Mapped[int | None] = mapped_column(Integer, nullable=True, default=3)
    is_external: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # True for NONE
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sr_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    project_seminar_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reported_teaching_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reported_total_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)

    commitments: Mapped[list[FacultyCommitment]] = relationship(
        "FacultyCommitment", back_populates="faculty", cascade="all, delete-orphan"
    )


class FacultyCommitment(Base):
    __tablename__ = "faculty_commitments"
    __table_args__ = (
        Index("ix_faculty_commitments_faculty", "faculty_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False)
    commitment_type: Mapped[str] = mapped_column(String(30), nullable=False)  # BLOCKED_SLOT | UNAVAILABLE_DAY | EXTERNAL_HOURS
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weekly_hours: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    faculty: Mapped[Faculty] = relationship("Faculty", back_populates="commitments")


class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (
        Index("ix_subjects_archived", "is_archived"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    short_name: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="REGULAR")  # REGULAR | TRAINING | ACTIVITY | PROJECT
    is_compulsory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    batch_scheduling_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="COORDINATED")  # COORDINATED | INDEPENDENT
    year_level: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="")  # COMPULSORY | SKILL | ELECTIVE | PROJECT | NON_ENTC
    syllabus_th_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_pr_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_tut_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class AcademicLoad(Base):
    __tablename__ = "academic_loads"
    __table_args__ = (
        Index("ix_academic_loads_term_div", "term_id", "division_id"),
        Index("ix_academic_loads_faculty", "faculty_id"),
        Index("ix_academic_loads_subject", "subject_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    division_id: Mapped[int] = mapped_column(ForeignKey("divisions.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    session_type: Mapped[str] = mapped_column(String(24), nullable=False, default="THEORY")  # THEORY | PRACTICAL | TUTORIAL | PROJECT | TRAINING | ACTIVITY
    weekly_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    block_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    group_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    preferred_room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    secondary_faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    display_faculty_code: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    # CONFIRMED | PROVISIONAL | PENDING_VERIFICATION | EXCLUDED
    attribution_status: Mapped[str] = mapped_column(String(24), nullable=False, default="CONFIRMED")
    is_provisional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority_tier: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    syllabus_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_diff_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    faculty_workload_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    load_row_id: Mapped[int | None] = mapped_column(ForeignKey("load_sheet_rows.id", ondelete="SET NULL"), nullable=True)
    correction_id: Mapped[int | None] = mapped_column(ForeignKey("data_corrections.id", ondelete="SET NULL"), nullable=True)

    division: Mapped[Division] = relationship("Division")
    subject: Mapped[Subject] = relationship("Subject")
    faculty: Mapped[Faculty | None] = relationship("Faculty", foreign_keys=[faculty_id])
    secondary_faculty: Mapped[Faculty | None] = relationship("Faculty", foreign_keys=[secondary_faculty_id])
    preferred_room: Mapped[Room | None] = relationship("Room")


class ScheduleSetting(Base):
    __tablename__ = "schedule_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
