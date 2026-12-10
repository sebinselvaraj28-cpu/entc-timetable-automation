"""Separated official Excel export routes (Master/Class, Lab, and Faculty workbooks)."""
from __future__ import annotations

import io
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.system import User
from app.services.exporter import (
    ExportFooterOptions,
    export_faculty_excel,
    export_lab_excel,
    export_master_or_class_excel,
)

router = APIRouter(prefix="/export", tags=["export"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _footer_opts(
    include_subject_legend: bool = Query(default=True),
    include_faculty_legend: bool = Query(default=True),
    include_signature_section: bool = Query(default=False),
    include_faculty_summary: bool = Query(default=False),
) -> ExportFooterOptions:
    return ExportFooterOptions(
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_signature_section=include_signature_section,
        include_faculty_summary=include_faculty_summary,
    )


def _xlsx_response(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/versions/{version_id}/classes")
def download_class_or_master_export(
    version_id: int,
    mode: str = Query(default="class-consolidated", pattern="^(master|class-individual|class-consolidated)$"),
    division_id: int | None = Query(default=None),
    footer: ExportFooterOptions = Depends(_footer_opts),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    try:
        data, filename = export_master_or_class_excel(db, version_id, mode, division_id, footer)
        return _xlsx_response(data, filename)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/versions/{version_id}/labs")
def download_lab_export(
    version_id: int,
    mode: str = Query(default="lab-consolidated", pattern="^(lab-individual|lab-consolidated)$"),
    room_id: int | None = Query(default=None),
    footer: ExportFooterOptions = Depends(_footer_opts),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    try:
        data, filename = export_lab_excel(db, version_id, mode, room_id, footer)
        return _xlsx_response(data, filename)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/versions/{version_id}/faculty")
def download_faculty_export(
    version_id: int,
    mode: str = Query(default="faculty-individual", pattern="^(faculty-individual|faculty-consolidated)$"),
    faculty_id: int | None = Query(default=None),
    footer: ExportFooterOptions = Depends(_footer_opts),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    try:
        data, filename = export_faculty_excel(db, version_id, mode, faculty_id, footer)
        return _xlsx_response(data, filename)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
