"""Immutable load-sheet views, upload preview/apply, and DataCorrection approval endpoints."""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.academic import AcademicTerm, Division, Faculty, Subject
from app.models.loadsheet import (
    DataCorrection,
    LoadSheetRow,
    LoadSheetUpload,
    TeachingRequirement,
)
from app.models.system import AuditLog, User
from app.schemas import CorrectionUpdateRequest, MarathiAttributionRequest, UploadApplyRequest
from app.services.loadsheet_parser import parse_loadsheet_excel

router = APIRouter(prefix="/loadsheet", tags=["Load Sheet & Corrections"])


def _active_term(db: Session) -> AcademicTerm:
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if not term:
        raise HTTPException(status_code=404, detail="No active academic term found")
    return term


@router.get("/raw")
def get_raw_loadsheet(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    uploads = (
        db.query(LoadSheetUpload)
        .filter(LoadSheetUpload.term_id == term.id)
        .order_by(LoadSheetUpload.id.desc())
        .all()
    )
    rows = (
        db.query(LoadSheetRow)
        .filter(LoadSheetRow.term_id == term.id)
        .order_by(LoadSheetRow.row_index)
        .all()
    )
    return {
        "term": {"id": term.id, "name": term.name},
        "uploads": [
            {
                "id": u.id,
                "filename": u.filename,
                "source_type": u.source_type,
                "status": u.status,
                "row_count": u.row_count,
                "summary": json.loads(u.raw_summary_json or "{}"),
                "uploaded_by": u.uploaded_by,
                "uploaded_at": u.uploaded_at.isoformat() if u.uploaded_at else None,
            }
            for u in uploads
        ],
        "rows": [
            {
                "id": r.id,
                "row_index": r.row_index,
                "sr_no": r.sr_no,
                "raw_faculty_name": r.raw_faculty_name,
                "raw_faculty_code": r.raw_faculty_code,
                "raw_division_text": r.raw_division_text,
                "raw_subject_name": r.raw_subject_name,
                "raw_th_hours": r.raw_th_hours,
                "raw_pr_hours": r.raw_pr_hours,
                "raw_total_hours": r.raw_total_hours,
                "raw_proj_sem_hours": r.raw_proj_sem_hours,
                "raw_teaching_load": r.raw_teaching_load,
                "raw_grand_total": r.raw_grand_total,
                "is_immutable": r.is_immutable,
            }
            for r in rows
        ],
    }


@router.post("/upload-preview")
async def preview_loadsheet_upload(
    file: UploadFile = File(...),
    _: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    content = await file.read()
    return parse_loadsheet_excel(content, file.filename or "uploaded_loadsheet.xlsx")


@router.post("/upload-apply")
def apply_uploaded_loadsheet(
    payload: UploadApplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    if not payload.rows:
        raise HTTPException(status_code=400, detail="No rows provided to import")

    upload = LoadSheetUpload(
        term_id=term.id,
        filename=payload.filename,
        uploaded_by=current_user.username,
        source_type="EXCEL_UPLOAD",
        status="APPLIED",
        row_count=len(payload.rows),
        raw_summary_json=json.dumps({"imported_rows": len(payload.rows), "notes": payload.notes}),
        notes=payload.notes,
    )
    db.add(upload)
    db.flush()

    faculty_by_code = {f.code.upper(): f for f in db.query(Faculty).filter(Faculty.term_id == term.id).all()}
    next_idx = db.query(LoadSheetRow).filter(LoadSheetRow.term_id == term.id).count() + 1

    created = 0
    for idx, r in enumerate(payload.rows, start=next_idx):
        code = str(r.get("faculty_code", "UNK")).upper()[:20]
        fac = faculty_by_code.get(code)
        if not fac:
            fac = Faculty(
                term_id=term.id,
                sr_no=int(r.get("sr_no", idx)),
                code=code,
                full_name=str(r.get("faculty_name", code)),
                project_seminar_hours=int(r.get("proj_sem_hours", 0)),
                reported_teaching_hours=int(r.get("total_hours", 0)),
                reported_total_hours=int(r.get("total_hours", 0)) + int(r.get("proj_sem_hours", 0)),
            )
            db.add(fac)
            db.flush()
            faculty_by_code[code] = fac

        db.add(
            LoadSheetRow(
                upload_id=upload.id,
                term_id=term.id,
                row_index=idx,
                sr_no=int(r.get("sr_no", idx)),
                faculty_id=fac.id,
                raw_faculty_name=str(r.get("faculty_name", fac.full_name)),
                raw_faculty_code=code,
                raw_division_text=str(r.get("division_text", "")),
                raw_subject_name=str(r.get("subject_name", "")),
                raw_th_hours=int(r.get("th_hours", 0)),
                raw_pr_hours=int(r.get("pr_hours", 0)),
                raw_total_hours=int(r.get("total_hours", 0)),
                raw_proj_sem_hours=int(r.get("proj_sem_hours", 0)),
                raw_teaching_load=int(r.get("total_hours", 0)),
                raw_grand_total=int(r.get("total_hours", 0)) + int(r.get("proj_sem_hours", 0)),
                is_immutable=True,
            )
        )
        created += 1

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="APPLY_LOADSHEET_UPLOAD",
            entity_type="LoadSheetUpload",
            entity_id=str(upload.id),
            details_json=json.dumps({"filename": payload.filename, "rows": created}),
        )
    )
    db.commit()
    return {"upload_id": upload.id, "rows_archived": created, "status": "APPLIED"}


@router.get("/corrections")
def list_corrections(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    items = (
        db.query(DataCorrection)
        .filter(DataCorrection.term_id == term.id)
        .order_by(DataCorrection.id)
        .all()
    )
    return {
        "corrections": [
            {
                "id": c.id,
                "load_row_id": c.load_row_id,
                "correction_type": c.correction_type,
                "title": c.title,
                "description": c.description,
                "raw_summary": c.raw_summary,
                "interpreted_summary": c.interpreted_summary,
                "status": c.status,
                "approved_by": c.approved_by,
                "approved_at": c.approved_at.isoformat() if c.approved_at else None,
            }
            for c in items
        ]
    }


@router.patch("/corrections/{correction_id}")
def update_correction(
    correction_id: int,
    payload: CorrectionUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    corr = db.query(DataCorrection).filter(DataCorrection.id == correction_id).first()
    if not corr:
        raise HTTPException(status_code=404, detail="DataCorrection not found")
    corr.status = payload.status
    if payload.interpreted_summary is not None:
        corr.interpreted_summary = payload.interpreted_summary
    if payload.status == "APPROVED":
        corr.approved_by = current_user.username
        corr.approved_at = datetime.now(timezone.utc)
        # Clear provisional flag on linked TeachingRequirements if verified
        for req in db.query(TeachingRequirement).filter(TeachingRequirement.correction_id == corr.id).all():
            if req.attribution_status == "PENDING_VERIFICATION" and corr.correction_type != "FACULTY_ATTRIBUTION":
                req.attribution_status = "CONFIRMED"
                req.is_provisional = False

    db.add(
        AuditLog(
            term_id=corr.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_CORRECTION",
            entity_type="DataCorrection",
            entity_id=str(corr.id),
            details_json=json.dumps({"status": payload.status, "notes": payload.notes or ""}),
        )
    )
    db.commit()
    return {"id": corr.id, "status": corr.status, "approved_by": corr.approved_by}


@router.post("/marathi-attribution")
def resolve_marathi_attribution(
    payload: MarathiAttributionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Update SE-A Marathi 1h lecture attribution cleanly without creating duplicate sessions."""
    term = _active_term(db)
    fac_vmj = db.query(Faculty).filter(Faculty.term_id == term.id, Faculty.code == "VMJ").one()
    fac_pg = db.query(Faculty).filter(Faculty.term_id == term.id, Faculty.code == "PG").one()
    se_a = db.query(Division).filter(Division.term_id == term.id, Division.name == "SE-A").one()
    marathi = db.query(Subject).filter(Subject.term_id == term.id, Subject.code == "AEC-282-ETC").one()

    req = (
        db.query(TeachingRequirement)
        .filter(
            TeachingRequirement.term_id == term.id,
            TeachingRequirement.division_id == se_a.id,
            TeachingRequirement.subject_id == marathi.id,
            TeachingRequirement.session_type == "THEORY",
        )
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="SE-A Marathi theory requirement not found")

    if payload.mode == "VMJ_ONLY":
        req.faculty_id = fac_vmj.id
        req.secondary_faculty_id = None
        req.display_faculty_code = "VMJ"
        req.attribution_status = "CONFIRMED"
        req.is_provisional = False
    elif payload.mode == "PG_ONLY":
        req.faculty_id = fac_pg.id
        req.secondary_faculty_id = None
        req.display_faculty_code = "PG"
        req.attribution_status = "CONFIRMED"
        req.is_provisional = False
    else:
        req.faculty_id = fac_vmj.id
        req.secondary_faculty_id = fac_pg.id
        req.display_faculty_code = "VMJ / PG"
        req.attribution_status = "PENDING_VERIFICATION"
        req.is_provisional = True

    if req.correction_id:
        corr = db.query(DataCorrection).filter(DataCorrection.id == req.correction_id).first()
        if corr:
            corr.status = "APPROVED" if payload.mode in ("VMJ_ONLY", "PG_ONLY") else "PENDING_VERIFICATION"
            corr.interpreted_summary = f"SE-A Marathi 1h lecture attributed to {req.display_faculty_code}"
            if corr.status == "APPROVED":
                corr.approved_by = current_user.username
                corr.approved_at = datetime.now(timezone.utc)

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="RESOLVE_MARATHI_ATTRIBUTION",
            entity_type="TeachingRequirement",
            entity_id=str(req.id),
            details_json=json.dumps({"mode": payload.mode, "display": req.display_faculty_code, "notes": payload.notes}),
        )
    )
    db.commit()
    return {
        "requirement_id": req.id,
        "display_faculty_code": req.display_faculty_code,
        "attribution_status": req.attribution_status,
    }


@router.get("/requirements")
def list_requirements(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    subj_map = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term.id).all()}
    div_map = {d.id: d for d in db.query(Division).filter(Division.term_id == term.id).all()}
    reqs = (
        db.query(TeachingRequirement)
        .filter(TeachingRequirement.term_id == term.id)
        .order_by(TeachingRequirement.id)
        .all()
    )
    return {
        "requirements": [
            {
                "id": r.id,
                "load_row_id": r.load_row_id,
                "division_id": r.division_id,
                "division_name": div_map[r.division_id].name if r.division_id in div_map else "External (Excluded)",
                "subject_id": r.subject_id,
                "subject_code": subj_map[r.subject_id].code if r.subject_id in subj_map else "",
                "subject_name": subj_map[r.subject_id].name if r.subject_id in subj_map else "",
                "display_faculty_code": r.display_faculty_code,
                "attribution_status": r.attribution_status,
                "session_type": r.session_type,
                "target_group_labels": r.target_group_labels,
                "weekly_hours": r.weekly_hours,
                "session_block_size": r.session_block_size,
                "faculty_workload_hours": r.faculty_workload_hours,
                "priority_tier": r.priority_tier,
                "syllabus_hours": r.syllabus_hours,
                "syllabus_diff_flag": r.syllabus_diff_flag,
                "syllabus_diff_note": r.syllabus_diff_note,
                "is_excluded": r.is_excluded,
                "is_provisional": r.is_provisional,
            }
            for r in reqs
        ]
    }
