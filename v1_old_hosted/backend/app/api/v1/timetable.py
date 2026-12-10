"""Master timetable generation, manual live-validated edits, adaptive rescheduling, change requests & exports."""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.engine.contracts import SolverConfig
from app.engine.solver import _compute_diff
from app.engine.validator import compute_unscheduled_items, evaluate_move_impact, validate_schedule
from app.models.academic import AcademicTerm, Faculty, Room
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ChangeRequest, ScheduleVersion, ScheduledSession
from app.models.system import AuditLog, User
from app.schemas import (
    AdvancedTestGenerateRequest,
    BatchLockRequest,
    BlankVersionCreateRequest,
    ChangeRequestDecision,
    DuplicateVersionRequest,
    GenerateScheduleRequest,
    HandmadeImportCommitRequest,
    MergePracticalRequest,
    MoveSessionRequest,
    P7BlockLockRequest,
    P7BlockReplaceRequest,
    PlacePaletteBlockRequest,
    PublishVersionRequest,
    RenameVersionRequest,
    RequirementHoursUpdateRequest,
    ResolveConflictRequest,
    SaveDraftRequest,
    ScopedRegenerateRequest,
    SessionCreateRequest,
    SessionEditRequest,
    SplitPracticalRequest,
)
from app.services.builder_service import (
    approve_version,
    create_blank_version,
    delete_working_version,
    duplicate_version,
    move_version_to_pipeline,
    place_palette_block,
    publish_schedule_version,
    rename_version,
    resume_version_editing,
    save_draft_version,
)
from app.services.curriculum_service import DEFAULT_HANDMADE_PATH
from app.services.editor_service import (
    _find_coordinated_siblings,
    _refresh_version_counters,
    _serialize_version_sessions,
    batch_toggle_lock,
    get_room_availability_for_slot,
    merge_practical_session,
    record_command_history,
    redo_version_command,
    resolve_conflict_sessions,
    split_practical_session,
    undo_version_command,
    validate_or_apply_move,
)
from app.services.exporter import (
    build_export_preview,
    export_common_labs_excel,
    export_consolidated_faculty_excel,
    export_division_excel,
    export_individual_faculty_excel,
    export_individual_lab_excel,
    export_master_excel,
    export_timetable_excel,
    export_timetable_pdf,
    resolve_export_options,
)
from app.services.p7_service import (
    is_entire_p7_locked,
    replace_p7_block,
    toggle_p7_block_lock,
)
from app.services.handmade_importer import commit_handmade_import, preview_handmade_import
from app.services.scheduler_bridge import (
    apply_experimental_version,
    build_solver_input_from_db,
    compute_version_impact,
    generate_advanced_test_version,
    generate_and_persist_schedule,
    generate_scoped_preview,
    restore_schedule_version,
)
from app.services.timetable_views import build_version_projections

router = APIRouter(prefix="/timetable", tags=["Timetable & Exports"])


def _active_term(db: Session) -> AcademicTerm:
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if not term:
        raise HTTPException(status_code=404, detail="No active academic term found")
    return term


def _revalidate_version_or_raise(
    db: Session,
    version: ScheduleVersion,
    baseline_sessions: list | None = None,
) -> None:
    """Validate proposed timetable edit against baseline, rejecting only newly introduced hard conflicts."""
    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version.id, locked_only=False
    )
    if baseline_sessions is not None:
        impact = evaluate_move_impact(solver_input, baseline_sessions, solver_input.baseline_sessions)
        if impact.hard_errors:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": impact.summary_message or "Hard scheduling constraint violated",
                    "conflicts": [e.explanation for e in impact.hard_errors],
                    "notifications": [n.model_dump() for n in impact.hard_errors],
                    "validation": impact.model_dump(),
                },
            )
        return

    unsched = compute_unscheduled_items(solver_input, solver_input.baseline_sessions)
    report = validate_schedule(solver_input, solver_input.baseline_sessions, unsched)
    if report.hard_conflicts:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Hard scheduling constraint violated",
                "conflicts": report.hard_conflicts,
                "notifications": [n.model_dump() for n in report.notifications if n.severity == "RED"],
            },
        )


@router.get("/versions")
def list_versions(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    versions = (
        db.query(ScheduleVersion)
        .filter(ScheduleVersion.term_id == term.id)
        .order_by(ScheduleVersion.version_number.desc())
        .all()
    )
    return {
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "name": v.name,
                "status": v.status,
                "version_type": v.version_type,
                "is_approved": getattr(v, "is_approved", False),
                "parent_version_id": v.parent_version_id,
                "solver_status": v.solver_status,
                "solve_time_ms": v.solve_time_ms,
                "total_required_hours": v.total_required_hours,
                "total_scheduled_hours": v.total_scheduled_hours,
                "total_unscheduled_hours": v.total_unscheduled_hours,
                "hard_conflicts_count": v.hard_conflicts_count,
                "created_by": v.created_by,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in versions
        ]
    }


@router.post("/generate")
def generate_timetable(
    payload: GenerateScheduleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    cfg = SolverConfig(
        random_seed=payload.random_seed,
        max_time_seconds=payload.max_time_seconds,
        perturbation_penalty=payload.perturbation_penalty,
        distribute_practicals=payload.distribute_practicals,
    )
    version, _ = generate_and_persist_schedule(
        db=db,
        term_id=term.id,
        name=payload.name,
        created_by=current_user.username,
        actor_role=current_user.role,
        base_version_id=payload.base_version_id,
        publish=payload.publish,
        config=cfg,
    )
    return build_version_projections(db, version.id)


@router.get("/versions/{version_id}")
def get_version_detail(version_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    return build_version_projections(db, version.id)


@router.get("/versions/{version_id}/room-availability")
def get_version_room_availability(
    version_id: int,
    day_of_week: int = Query(..., ge=0, le=4),
    period_no: int = Query(..., ge=1, le=7),
    duration_periods: int = Query(default=1, ge=1, le=2),
    exclude_session_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return get_room_availability_for_slot(
        db,
        version_id,
        day_of_week,
        period_no,
        duration_periods=duration_periods,
        exclude_session_id=exclude_session_id,
    )


@router.post("/versions/{version_id}/save-draft")
def save_draft_endpoint(
    version_id: int,
    payload: SaveDraftRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN")),
):
    ver = save_draft_version(
        db,
        version_id,
        name=payload.name if payload else None,
        notes=payload.notes if payload else None,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return build_version_projections(db, ver.id)


@router.post("/versions/{version_id}/move-to-pipeline")
def move_to_pipeline_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN")),
):
    ver = move_version_to_pipeline(
        db, version_id, actor_username=current_user.username, actor_role=current_user.role
    )
    return build_version_projections(db, ver.id)


@router.post("/versions/{version_id}/resume-draft")
def resume_draft_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN")),
):
    ver = resume_version_editing(
        db, version_id, actor_username=current_user.username, actor_role=current_user.role
    )
    return build_version_projections(db, ver.id)


@router.post("/versions/{version_id}/publish")
def publish_version(
    version_id: int,
    payload: PublishVersionRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    version = publish_schedule_version(
        db,
        version_id,
        confirm=(payload.confirm if payload is not None else True),
        notes=(payload.notes if payload is not None else ""),
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return {"id": version.id, "status": version.status, "is_approved": version.is_approved}


@router.post("/versions/{version_id}/restore")
def restore_version(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    restored = restore_schedule_version(
        db, version_id, actor_username=current_user.username, actor_role=current_user.role
    )
    return build_version_projections(db, restored.id)


@router.patch("/sessions/{session_id}")
def edit_master_session(
    session_id: int,
    payload: SessionEditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    sess = db.query(ScheduledSession).filter(ScheduledSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == sess.version_id).one()

    assign_none = bool(
        payload.display_faculty_code is not None
        and payload.display_faculty_code.strip().upper() == "NONE"
        and payload.faculty_id is None
    )

    # Protect locked session from positional/resource moves unless explicitly unlocked first
    attr_moving = (
        (payload.day_of_week is not None and payload.day_of_week != sess.day_of_week)
        or (payload.start_period is not None and payload.start_period != sess.start_period)
        or (payload.room_id is not None and payload.room_id != sess.room_id)
        or (payload.faculty_id is not None and payload.faculty_id != sess.faculty_id)
        or (assign_none and (sess.faculty_id is not None or (sess.display_faculty_code or "") != "NONE"))
    )
    will_be_locked = payload.is_locked if payload.is_locked is not None else sess.is_locked
    if sess.start_period == 7 and is_entire_p7_locked(db, version.term_id) and (attr_moving or payload.is_locked is False):
        raise HTTPException(
            status_code=409,
            detail={"message": "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before editing or unlocking P7 sessions.", "conflicts": [f"Session #{sess.id} is in locked P7."]},
        )
    if sess.is_locked and will_be_locked and attr_moving:
        raise HTTPException(
            status_code=409,
            detail={"message": "Locked session cannot be moved or reassigned until unlocked.", "conflicts": [f"Session #{sess.id} is locked."]},
        )

    pre_input = build_solver_input_from_db(db=db, term_id=version.term_id, base_version_id=version.id, locked_only=False)
    before_rows = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version.id).order_by(ScheduledSession.id).all()
    )
    before_snap = _serialize_version_sessions(before_rows)

    if payload.day_of_week is not None:
        sess.day_of_week = payload.day_of_week
    if payload.start_period is not None:
        sess.start_period = payload.start_period
    if payload.room_id is not None:
        if not db.query(Room).filter(Room.id == payload.room_id).first():
            raise HTTPException(status_code=404, detail="Room not found")
        sess.room_id = payload.room_id
    if assign_none:
        sess.faculty_id = None
        sess.secondary_faculty_id = None
        sess.display_faculty_code = "NONE"
    elif payload.faculty_id is not None:
        fac = db.query(Faculty).filter(Faculty.id == payload.faculty_id).first()
        if not fac:
            raise HTTPException(status_code=404, detail="Faculty not found")
        sess.faculty_id = fac.id
        sess.secondary_faculty_id = None
        sess.display_faculty_code = payload.display_faculty_code or fac.code
    elif payload.display_faculty_code is not None:
        sess.display_faculty_code = payload.display_faculty_code
    if payload.is_locked is not None:
        sess.is_locked = payload.is_locked
    if payload.notes is not None:
        sess.notes = payload.notes

    db.flush()
    _revalidate_version_or_raise(db, version, baseline_sessions=pre_input.baseline_sessions)
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version.id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="EDIT_MASTER_SESSION",
        summary=f"Edited session #{sess.id}",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    _refresh_version_counters(db, version)
    db.commit()
    return build_version_projections(db, version.id)


@router.post("/versions/{version_id}/sessions")
def add_master_session(
    version_id: int,
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    pre_input = build_solver_input_from_db(db=db, term_id=version.term_id, base_version_id=version.id, locked_only=False)
    before_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version.id).order_by(ScheduledSession.id).all()
    )
    is_none_fac = (payload.display_faculty_code or "").strip().upper() == "NONE" and payload.faculty_id is None
    sess = ScheduledSession(
        version_id=version.id,
        requirement_id=payload.requirement_id,
        faculty_id=None if is_none_fac else payload.faculty_id,
        secondary_faculty_id=None if is_none_fac else payload.secondary_faculty_id,
        display_faculty_code="NONE" if is_none_fac else payload.display_faculty_code,
        subject_id=payload.subject_id,
        division_id=payload.division_id,
        practical_group_id=payload.practical_group_id,
        room_id=payload.room_id,
        day_of_week=payload.day_of_week,
        start_period=payload.start_period,
        duration_periods=payload.duration_periods,
        session_type=payload.session_type,
        is_locked=payload.is_locked,
        is_provisional=payload.is_provisional,
        attribution_status="CONFIRMED",
        notes=payload.notes,
    )
    db.add(sess)
    db.flush()
    _revalidate_version_or_raise(db, version, baseline_sessions=pre_input.baseline_sessions)
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version.id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="ADD_MASTER_SESSION",
        summary=f"Added session #{sess.id}",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    _refresh_version_counters(db, version)
    db.add(
        AuditLog(
            term_id=version.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="ADD_MASTER_SESSION",
            entity_type="ScheduledSession",
            entity_id=str(sess.id),
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    return build_version_projections(db, version.id)


@router.delete("/sessions/{session_id}")
def delete_master_session(
    session_id: int,
    delete_coordinated: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    sess = db.query(ScheduledSession).filter(ScheduledSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == sess.version_id).first()
    version_id = sess.version_id
    all_rows = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
        if version
        else [sess]
    )
    rows_to_delete = (
        _find_coordinated_siblings(all_rows, sess, db=db)
        if delete_coordinated and sess.session_type == "PRACTICAL"
        else [sess]
    )
    if any(r.start_period == 7 for r in rows_to_delete) and is_entire_p7_locked(db, version.term_id if version else None):
        raise HTTPException(status_code=409, detail={"message": "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before deleting P7 sessions.", "conflicts": [f"Session #{sess.id} is in locked P7."]})
    if any(r.is_locked for r in rows_to_delete):
        raise HTTPException(status_code=409, detail={"message": "Unlock locked session before deleting", "conflicts": [f"Session #{sess.id} is locked."]})
    pre_input = (
        build_solver_input_from_db(db=db, term_id=version.term_id, base_version_id=version.id, locked_only=False)
        if version
        else None
    )
    before_snap = _serialize_version_sessions(all_rows) if version else []
    for rdel in rows_to_delete:
        db.delete(rdel)
    db.flush()
    if version:
        _revalidate_version_or_raise(db, version, baseline_sessions=pre_input.baseline_sessions if pre_input else None)
        after_rows = db.query(ScheduledSession).filter(ScheduledSession.version_id == version.id).order_by(ScheduledSession.id).all()
        after_snap = _serialize_version_sessions(after_rows)
        record_command_history(
            db,
            term_id=version.term_id,
            version_id=version.id,
            action_type="DELETE_MASTER_SESSION",
            summary=f"Deleted {len(rows_to_delete)} session block(s) (#{session_id})",
            before_snapshot=before_snap,
            after_snapshot=after_snap,
            actor_username=current_user.username,
            actor_role=current_user.role,
        )
        _refresh_version_counters(db, version)
        version.total_scheduled_hours = sum(s.duration_periods for s in after_rows if s.start_period <= 6)
    db.add(
        AuditLog(
            term_id=version.term_id if version else None,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="DELETE_MASTER_SESSION",
            entity_type="ScheduledSession",
            entity_id=str(session_id),
            details_json="{}",
        )
    )
    db.commit()
    return build_version_projections(db, version_id)


@router.patch("/requirements/{req_id}/hours")
def update_requirement_hours_and_reschedule(
    req_id: int,
    payload: RequirementHoursUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Increase or decrease subject TH/PR hours mid-semester and generate minimal-perturbation candidate."""
    req = db.query(TeachingRequirement).filter(TeachingRequirement.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="TeachingRequirement not found")
    if payload.weekly_hours < 0:
        raise HTTPException(status_code=400, detail="weekly_hours must be >= 0")

    old_hours = req.weekly_hours
    gids = json.loads(req.target_group_ids_json or "[]")

    base_ver = (
        db.query(ScheduleVersion)
        .filter(ScheduleVersion.term_id == req.term_id, ScheduleVersion.status == "PUBLISHED")
        .order_by(ScheduleVersion.version_number.desc())
        .first()
    )
    if not base_ver:
        base_ver = (
            db.query(ScheduleVersion)
            .filter(ScheduleVersion.term_id == req.term_id)
            .order_by(ScheduleVersion.version_number.desc())
            .first()
        )
    if not base_ver:
        raise HTTPException(status_code=400, detail="Generate a baseline timetable before adaptive rescheduling")

    req.weekly_hours = payload.weekly_hours
    req.sessions_per_week = max(0, payload.weekly_hours // req.session_block_size)
    req.faculty_workload_hours = payload.weekly_hours * (len(gids) if req.session_type == "PRACTICAL" and gids else 1)
    db.flush()

    penalty = 500 if payload.reschedule_mode == "INCREMENTAL" else 0
    cand_ver, output = generate_and_persist_schedule(
        db=db,
        term_id=req.term_id,
        name=f"Candidate Revision (Req #{req.id}: {old_hours}h -> {payload.weekly_hours}h)",
        created_by=current_user.username,
        actor_role=current_user.role,
        base_version_id=base_ver.id,
        publish=False,
        config=SolverConfig(perturbation_penalty=penalty, max_time_seconds=25),
    )

    cr = ChangeRequest(
        term_id=req.term_id,
        base_version_id=base_ver.id,
        candidate_version_id=cand_ver.id,
        requirement_id=req.id,
        request_type="HOURS_CHANGE",
        requested_by=current_user.username,
        old_value_json=json.dumps({"weekly_hours": old_hours}),
        new_value_json=json.dumps({"weekly_hours": payload.weekly_hours}),
        reason=payload.reason,
        impact_summary_json=json.dumps(
            {
                "moved_or_changed_sessions": len(output.diff_from_baseline),
                "diff": [d.model_dump() for d in output.diff_from_baseline],
                "candidate_unscheduled_hours": output.total_unscheduled_hours,
                "hard_conflicts": len(output.cross_check.hard_conflicts),
            }
        ),
        status="GENERATED",
    )
    db.add(cr)
    db.commit()
    db.refresh(cr)
    return {
        "change_request_id": cr.id,
        "candidate_version_id": cand_ver.id,
        "diff": [d.model_dump() for d in output.diff_from_baseline],
        "candidate": build_version_projections(db, cand_ver.id),
    }


@router.get("/change-requests")
def list_change_requests(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    items = db.query(ChangeRequest).filter(ChangeRequest.term_id == term.id).order_by(ChangeRequest.id.desc()).all()
    return {
        "change_requests": [
            {
                "id": c.id,
                "base_version_id": c.base_version_id,
                "candidate_version_id": c.candidate_version_id,
                "requirement_id": c.requirement_id,
                "request_type": c.request_type,
                "requested_by": c.requested_by,
                "old_value": json.loads(c.old_value_json or "{}"),
                "new_value": json.loads(c.new_value_json or "{}"),
                "reason": c.reason,
                "impact_summary": json.loads(c.impact_summary_json or "{}"),
                "status": c.status,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in items
        ]
    }


@router.post("/change-requests/{cr_id}/decision")
def decide_change_request(
    cr_id: int,
    payload: ChangeRequestDecision,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    cr = db.query(ChangeRequest).filter(ChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="ChangeRequest not found")

    if payload.action == "APPLY":
        if cr.candidate_version_id:
            db.query(ScheduleVersion).filter(
                ScheduleVersion.term_id == cr.term_id, ScheduleVersion.status == "PUBLISHED"
            ).update({"status": "ARCHIVED"})
            cand = db.query(ScheduleVersion).filter(ScheduleVersion.id == cr.candidate_version_id).first()
            if cand:
                cand.status = "PUBLISHED"
        cr.status = "APPLIED"
    else:
        if cr.candidate_version_id:
            cand = db.query(ScheduleVersion).filter(ScheduleVersion.id == cr.candidate_version_id).first()
            if cand and cand.status == "DRAFT":
                cand.status = "ARCHIVED"
        cr.status = "REJECTED"
    cr.resolved_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            term_id=cr.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action=f"CHANGE_REQUEST_{cr.status}",
            entity_type="ChangeRequest",
            entity_id=str(cr.id),
            details_json=json.dumps({"reason": payload.reason}),
        )
    )
    db.commit()
    return {"id": cr.id, "status": cr.status, "published_version_id": cr.candidate_version_id if cr.status == "APPLIED" else None}


def _xlsx_response(data: bytes, filename: str) -> Response:
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/versions/{version_id}/export/preview")
def preview_export_layout(
    version_id: int,
    category: str = Query(default="MASTER"),
    target_id: int | None = Query(default=None),
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    return build_export_preview(db, version_id, category=category, target_id=target_id, options=opts)


@router.get("/versions/{version_id}/export/excel")
def download_excel(
    version_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_master_excel(db, version_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/master")
def download_master_excel(
    version_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_master_excel(db, version_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/division/{division_id}")
def download_division_excel(
    version_id: int,
    division_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_division_excel(db, version_id, division_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/labs/common")
def download_common_labs_excel(
    version_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_common_labs_excel(db, version_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/lab/{room_id}")
def download_individual_lab_excel(
    version_id: int,
    room_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_individual_lab_excel(db, version_id, room_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/faculty/consolidated")
def download_consolidated_faculty_excel(
    version_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_consolidated_faculty_excel(db, version_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/faculty/{faculty_id}")
def download_individual_faculty_excel(
    version_id: int,
    faculty_id: int,
    include_subject_legend: bool | None = Query(default=None),
    include_faculty_legend: bool | None = Query(default=None),
    include_faculty_summary: bool | None = Query(default=None),
    include_tt_incharge_sig: bool | None = Query(default=None),
    include_hod_sig: bool | None = Query(default=None),
    include_dean_sig: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    opts = resolve_export_options(
        db,
        include_subject_legend=include_subject_legend,
        include_faculty_legend=include_faculty_legend,
        include_faculty_summary=include_faculty_summary,
        include_tt_incharge_sig=include_tt_incharge_sig,
        include_hod_sig=include_hod_sig,
        include_dean_sig=include_dean_sig,
    )
    data, fname = export_individual_faculty_excel(db, version_id, faculty_id, options=opts)
    return _xlsx_response(data, fname)


@router.get("/versions/{version_id}/export/pdf")
def download_pdf(version_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    data = export_timetable_pdf(db, version_id)
    filename = f"ENTC_Term2_Master_v{version.version_number}.pdf"
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/versions/{version_id}/move")
def move_or_validate_session(
    version_id: int,
    payload: MoveSessionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Dry-run validate (during drag hover) or commit coordinated/local session move."""
    res = validate_or_apply_move(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/resolve-conflict")
def resolve_conflict_endpoint(
    version_id: int,
    payload: ResolveConflictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Dry-run preview or apply conflict-free room/slot resolution for an existing timetable clash."""
    res = resolve_conflict_sessions(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/split-practical")
def split_practical_endpoint(
    version_id: int,
    payload: SplitPracticalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = split_practical_session(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/resolve-conflict")
def resolve_conflict_endpoint(
    version_id: int,
    payload: ResolveConflictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Dry-run preview or apply conflict-free room/slot resolution for an existing timetable clash."""
    res = resolve_conflict_sessions(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/merge-practical")
def merge_practical_endpoint(
    version_id: int,
    payload: MergePracticalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = merge_practical_session(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/resolve-conflict")
def resolve_conflict_endpoint(
    version_id: int,
    payload: ResolveConflictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Dry-run preview or apply conflict-free room/slot resolution for an existing timetable clash."""
    res = resolve_conflict_sessions(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/lock")
def batch_lock_endpoint(
    version_id: int,
    payload: BatchLockRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = batch_toggle_lock(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/undo")
def undo_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = undo_version_command(db, version_id, actor_username=current_user.username, actor_role=current_user.role)
    res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/redo")
def redo_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = redo_version_command(db, version_id, actor_username=current_user.username, actor_role=current_user.role)
    res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/regenerate-preview")
def regenerate_preview_endpoint(
    version_id: int,
    payload: ScopedRegenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    cfg = SolverConfig(random_seed=payload.random_seed, max_time_seconds=payload.max_time_seconds)
    return generate_scoped_preview(
        db,
        version_id,
        scope=payload.scope,
        name=payload.name,
        target_division_id=payload.target_division_id,
        filter_division_id=payload.filter_division_id,
        filter_day_of_week=payload.filter_day_of_week,
        filter_faculty_id=payload.filter_faculty_id,
        filter_room_id=payload.filter_room_id,
        allow_cross_class_resolution=payload.allow_cross_class_resolution,
        created_by=current_user.username,
        actor_role=current_user.role,
        config=cfg,
    )


@router.get("/versions/{id1}/compare/{id2}")
def compare_versions_endpoint(
    id1: int,
    id2: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    v1 = db.query(ScheduleVersion).filter(ScheduleVersion.id == id1).first()
    v2 = db.query(ScheduleVersion).filter(ScheduleVersion.id == id2).first()
    if not v1 or not v2:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    in1 = build_solver_input_from_db(db=db, term_id=v1.term_id, base_version_id=v1.id, locked_only=False)
    in2 = build_solver_input_from_db(db=db, term_id=v2.term_id, base_version_id=v2.id, locked_only=False)
    diff = _compute_diff(in1.baseline_sessions, in2.baseline_sessions)
    return {
        "from_version": {"id": v1.id, "version_number": v1.version_number, "name": v1.name},
        "to_version": {"id": v2.id, "version_number": v2.version_number, "name": v2.name},
        "diff": [d.model_dump() for d in diff],
    }


@router.get("/versions/{id1}/impact/{id2}")
def version_impact_endpoint(
    id1: int,
    id2: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return compute_version_impact(db, id1, id2)


@router.post("/advanced-test/generate")
def advanced_test_generate_endpoint(
    payload: AdvancedTestGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    return generate_advanced_test_version(
        db=db,
        term_id=term.id,
        base_version_id=payload.base_version_id,
        mode=payload.mode,
        name=payload.name,
        optimize_lab_utilization=payload.optimize_lab_utilization,
        target_lab_utilization_pct=payload.target_lab_utilization_pct,
        balance_faculty_workload=payload.balance_faculty_workload,
        minimize_changes=payload.minimize_changes,
        random_seed=payload.random_seed,
        max_time_seconds=payload.max_time_seconds,
        created_by=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/versions/{version_id}/apply-experimental")
def apply_experimental_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    approved = apply_experimental_version(
        db, version_id, actor_username=current_user.username, actor_role=current_user.role
    )
    return build_version_projections(db, approved.id)


@router.post("/versions/{version_id}/discard-experimental")
def discard_experimental_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    ver.status = "ARCHIVED"
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="DISCARD_EXPERIMENTAL_TIMETABLE",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"name": ver.name}),
        )
    )
    db.commit()
    return {"id": ver.id, "status": ver.status}


@router.post("/versions/blank")
def create_blank_version_endpoint(
    payload: BlankVersionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    ver = create_blank_version(
        db,
        term.id,
        name=payload.name,
        notes=payload.notes,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return build_version_projections(db, ver.id)


@router.post("/versions/{version_id}/duplicate")
def duplicate_version_endpoint(
    version_id: int,
    payload: DuplicateVersionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    ver = duplicate_version(
        db,
        version_id,
        name=payload.name,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return build_version_projections(db, ver.id)


@router.patch("/versions/{version_id}/rename")
def rename_version_endpoint(
    version_id: int,
    payload: RenameVersionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    ver = rename_version(
        db,
        version_id,
        payload.name,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return {"id": ver.id, "version_number": ver.version_number, "name": ver.name, "status": ver.status}


@router.post("/versions/{version_id}/approve")
def approve_version_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    ver = approve_version(
        db,
        version_id,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return {"id": ver.id, "status": ver.status, "is_approved": ver.is_approved}


@router.delete("/versions/{version_id}")
def delete_version_endpoint(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return delete_working_version(
        db,
        version_id,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )


@router.post("/versions/{version_id}/place-block")
def place_palette_block_endpoint(
    version_id: int,
    payload: PlacePaletteBlockRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = place_palette_block(
        db,
        version_id,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/resolve-conflict")
def resolve_conflict_endpoint(
    version_id: int,
    payload: ResolveConflictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Dry-run preview or apply conflict-free room/slot resolution for an existing timetable clash."""
    res = resolve_conflict_sessions(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/import/preview")
async def import_handmade_preview_endpoint(
    use_reference_handmade: bool = Query(default=False),
    file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    if file is not None:
        content = await file.read()
        fname = file.filename or "handmade_timetable.xlsx"
    elif use_reference_handmade and DEFAULT_HANDMADE_PATH.exists():
        content = DEFAULT_HANDMADE_PATH.read_bytes()
        fname = DEFAULT_HANDMADE_PATH.name
    else:
        raise HTTPException(status_code=400, detail="Please upload an Excel workbook (.xlsx) or specify use_reference_handmade=true.")
    return preview_handmade_import(db, term.id, content, fname)


@router.post("/import/commit")
def import_handmade_commit_endpoint(
    payload: HandmadeImportCommitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    ver, report = commit_handmade_import(
        db,
        term.id,
        payload,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    proj = build_version_projections(db, ver.id)
    proj["import_report"] = report
    return proj


@router.post("/versions/{version_id}/p7/lock-block")
def p7_lock_block_endpoint(
    version_id: int,
    payload: P7BlockLockRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Option B: Lock or unlock a single division+weekday P7 block independently."""
    res = toggle_p7_block_lock(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    res["projection"] = build_version_projections(db, version_id)
    return res


@router.post("/versions/{version_id}/p7/replace")
def p7_replace_block_endpoint(
    version_id: int,
    payload: P7BlockReplaceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    """Option C: Replace an unlocked P7 block with a subject or institutional/custom activity."""
    res = replace_p7_block(
        db, version_id, payload, actor_username=current_user.username, actor_role=current_user.role
    )
    if not payload.dry_run:
        res["projection"] = build_version_projections(db, version_id)
    return res
