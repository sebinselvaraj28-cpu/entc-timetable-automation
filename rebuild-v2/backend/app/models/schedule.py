"""Timetable version and scheduled session ORM models with indexed lookups."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"
    __table_args__ = (
        Index("ix_schedule_versions_term_status", "term_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")  # DRAFT | READY_FOR_REVIEW | PUBLISHED | ARCHIVED
    is_blank: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parent_version_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_versions.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list[ScheduledSession]] = relationship(
        "ScheduledSession", back_populates="version", cascade="all, delete-orphan"
    )
    unscheduled_items: Mapped[list[UnscheduledLoad]] = relationship(
        "UnscheduledLoad", back_populates="version", cascade="all, delete-orphan"
    )


class ScheduledSession(Base):
    __tablename__ = "scheduled_sessions"
    __table_args__ = (
        Index("ix_sessions_version_day_period", "version_id", "day_of_week", "start_period"),
        Index("ix_sessions_version_division", "version_id", "division_id"),
        Index("ix_sessions_version_faculty", "version_id", "faculty_id"),
        Index("ix_sessions_version_room", "version_id", "room_id"),
        Index("ix_sessions_sync_group", "sync_group_id"),
        Index("ix_sessions_split_group", "split_group_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    load_id: Mapped[int | None] = mapped_column(ForeignKey("academic_loads.id", ondelete="SET NULL"), nullable=True)
    division_id: Mapped[int] = mapped_column(ForeignKey("divisions.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    practical_group_id: Mapped[int | None] = mapped_column(ForeignKey("batch_groups.id", ondelete="SET NULL"), nullable=True)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon..4=Fri
    start_period: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..7
    duration_periods: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    session_type: Mapped[str] = mapped_column(String(24), nullable=False, default="THEORY")
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sync_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    split_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    split_part_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    version: Mapped[ScheduleVersion] = relationship("ScheduleVersion", back_populates="sessions")


class UnscheduledLoad(Base):
    __tablename__ = "unscheduled_loads"
    __table_args__ = (
        Index("ix_unscheduled_version", "version_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("schedule_versions.id", ondelete="CASCADE"), nullable=False)
    load_id: Mapped[int | None] = mapped_column(ForeignKey("academic_loads.id", ondelete="SET NULL"), nullable=True)
    division_name: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_short_name: Mapped[str] = mapped_column(String(40), nullable=False)
    session_type: Mapped[str] = mapped_column(String(24), nullable=False)
    missing_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")

    version: Mapped[ScheduleVersion] = relationship("ScheduleVersion", back_populates="unscheduled_items")
