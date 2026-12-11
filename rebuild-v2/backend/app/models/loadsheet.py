"""Load-sheet provenance: preserved source uploads, raw rows and approved data corrections."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LoadSheetUpload(Base):
    """One imported load sheet (spreadsheet, photo transcription or legacy seed). Never overwritten."""

    __tablename__ = "load_sheet_uploads"
    __table_args__ = (Index("ix_load_sheet_uploads_term", "term_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False, default="XLSX")  # XLSX | SEED_PHOTO | LEGACY_IMPORT
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PREVIEW")  # PREVIEW | APPLIED | REJECTED
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    uploaded_by: Mapped[str] = mapped_column(String(60), nullable=False, default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class LoadSheetRow(Base):
    """Immutable raw row exactly as read from the source, before any interpretation."""

    __tablename__ = "load_sheet_rows"
    __table_args__ = (
        UniqueConstraint("upload_id", "row_index", name="uq_load_row_upload_index"),
        Index("ix_load_sheet_rows_faculty", "faculty_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("load_sheet_uploads.id", ondelete="CASCADE"), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    sr_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    raw_faculty_code: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    raw_faculty_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    raw_division_text: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    raw_subject_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    raw_th_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_pr_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_total_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_proj_sem_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_teaching_load: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_grand_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_immutable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DataCorrection(Base):
    """A documented interpretation of a raw row (split, exclusion, provisional hours) and its approval state."""

    __tablename__ = "data_corrections"
    __table_args__ = (Index("ix_data_corrections_status", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    load_row_id: Mapped[int | None] = mapped_column(ForeignKey("load_sheet_rows.id", ondelete="SET NULL"), nullable=True)
    ref_key: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    correction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    raw_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    interpreted_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING_VERIFICATION")  # APPROVED | PENDING_VERIFICATION
    approved_by: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
