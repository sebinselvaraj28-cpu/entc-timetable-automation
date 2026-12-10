"""Immutable load-sheet uploads, explicit data corrections, and teaching requirements."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class LoadSheetUpload(Base):
    __tablename__ = "load_sheet_uploads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="SEED_PHOTO")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="APPLIED")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class LoadSheetRow(Base):
    """Immutable raw faculty load-sheet entry."""

    __tablename__ = "load_sheet_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("load_sheet_uploads.id", ondelete="CASCADE"), nullable=False)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    sr_no: Mapped[int] = mapped_column(Integer, nullable=False)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id"), nullable=False)
    raw_faculty_name: Mapped[str] = mapped_column(String(120), nullable=False)
    raw_faculty_code: Mapped[str] = mapped_column(String(20), nullable=False)
    raw_division_text: Mapped[str] = mapped_column(String(80), nullable=False)
    raw_subject_name: Mapped[str] = mapped_column(String(180), nullable=False)
    raw_th_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_pr_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_total_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_proj_sem_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_teaching_load: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_grand_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_immutable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DataCorrection(Base):
    """Audited departmental rule or correction interpreting raw load-sheet entries."""

    __tablename__ = "data_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    load_row_id: Mapped[int | None] = mapped_column(ForeignKey("load_sheet_rows.id"), nullable=True)
    correction_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    raw_summary: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    interpreted_summary: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="APPROVED")
    approved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TeachingRequirement(Base):
    """Normalized scheduling requirement derived from an immutable LoadSheetRow."""

    __tablename__ = "teaching_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    load_row_id: Mapped[int | None] = mapped_column(ForeignKey("load_sheet_rows.id", ondelete="CASCADE"), nullable=True)
    correction_id: Mapped[int | None] = mapped_column(ForeignKey("data_corrections.id"), nullable=True)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id"), nullable=True)
    secondary_faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id"), nullable=True)
    display_faculty_code: Mapped[str] = mapped_column(String(40), nullable=False)
    attribution_status: Mapped[str] = mapped_column(String(30), nullable=False, default="CONFIRMED")
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="CONFIRMED")
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="LOAD_SHEET")
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), nullable=False)
    division_id: Mapped[int | None] = mapped_column(ForeignKey("divisions.id"), nullable=True)
    session_type: Mapped[str] = mapped_column(String(20), nullable=False)  # THEORY | PRACTICAL | TUTORIAL | TRAINING | ACTIVITY | SPECIAL | PROJECT
    target_group_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    target_group_labels: Mapped[str] = mapped_column(String(120), nullable=False, default="ALL")
    weekly_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    session_block_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sessions_per_week: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    faculty_workload_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority_tier: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    preferred_periods_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    syllabus_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_diff_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    syllabus_diff_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_provisional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_supplementary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    load_row: Mapped[LoadSheetRow | None] = relationship("LoadSheetRow")
    correction: Mapped[DataCorrection | None] = relationship("DataCorrection")
