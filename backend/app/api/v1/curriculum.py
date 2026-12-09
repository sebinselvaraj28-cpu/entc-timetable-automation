"""Curriculum verification, Subject & Curriculum Manager, Constraint Policy & Builder Palette APIs (V17)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.academic import AcademicTerm
from app.models.system import User
from app.schemas import (
    ConstraintPolicyUpdateRequest,
    SubjectCreateRequest,
    SubjectUpdateRequest,
    VerificationApproveRequest,
    VerificationRowUpdateRequest,
)
from app.services.curriculum_service import (
    approve_verification_load,
    archive_subject_curriculum,
    calculate_capacity_impact,
    create_subject_curriculum,
    extract_and_compare_workbooks,
    get_builder_palette,
    get_constraint_policy,
    get_verification_state,
    list_subjects_manager,
    reset_verification_load,
    update_constraint_policy,
    update_subject_curriculum,
    update_verification_row,
)

router = APIRouter(prefix="/curriculum", tags=["Curriculum & Verification"])


def _active_term(db: Session) -> AcademicTerm:
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if not term:
        raise HTTPException(status_code=404, detail="No active academic term found")
    return term


@router.get("/verification")
def get_verification(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    return get_verification_state(db, term.id)


@router.post("/extract-compare")
async def extract_compare(
    handmade_file: UploadFile | None = File(default=None),
    generated_file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    h_bytes = await handmade_file.read() if handmade_file else None
    g_bytes = await generated_file.read() if generated_file else None
    h_name = handmade_file.filename if handmade_file and handmade_file.filename else "Current Master Timetable.xlsx"
    g_name = generated_file.filename if generated_file and generated_file.filename else "ENTC_Master_Timetable.xlsx"
    return extract_and_compare_workbooks(
        db,
        term.id,
        handmade_bytes=h_bytes,
        generated_bytes=g_bytes,
        handmade_name=h_name,
        generated_name=g_name,
    )


@router.patch("/verification/rows/{row_key:path}")
def patch_verification_row(
    row_key: str,
    payload: VerificationRowUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    return update_verification_row(
        db,
        term.id,
        row_key,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/verification/approve")
def approve_verification(
    payload: VerificationApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    return approve_verification_load(
        db,
        term.id,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/verification/reset")
def reset_verification(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    return reset_verification_load(
        db,
        term.id,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/constraints")
def get_constraints(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return {"policy": get_constraint_policy(db)}


@router.put("/constraints")
def put_constraints(
    payload: ConstraintPolicyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return {
        "policy": update_constraint_policy(
            db,
            payload,
            actor_username=current_user.username,
            actor_role=current_user.role,
        )
    }


@router.get("/subjects")
def get_subjects(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    term = _active_term(db)
    return list_subjects_manager(db, term.id, include_archived=include_archived)


@router.post("/subjects")
def create_subject(
    payload: SubjectCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    return create_subject_curriculum(
        db,
        term.id,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.patch("/subjects/{subject_id}")
def patch_subject(
    subject_id: int,
    payload: SubjectUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return update_subject_curriculum(
        db,
        subject_id,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/subjects/{subject_id}/archive")
def archive_subject(
    subject_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return archive_subject_curriculum(
        db,
        subject_id,
        unarchive=False,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/subjects/{subject_id}/unarchive")
def unarchive_subject(
    subject_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return archive_subject_curriculum(
        db,
        subject_id,
        unarchive=True,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.get("/capacity-impact")
def get_capacity_impact(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    return calculate_capacity_impact(db, term.id)


@router.get("/palette")
def get_palette(
    version_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    term = _active_term(db)
    return get_builder_palette(db, term.id, version_id=version_id)
