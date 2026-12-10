"""Timetable routes: versions, generation, blank builder, session CRUD, validation, and heatmaps."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.schedule import ScheduledSession, ScheduleVersion
from app.models.system import AuditLog, User
from app.schemas.timetable import (
    ConflictItemOut,
    RoomHeatmapItemOut,
    SessionCreateRequest,
    SessionOut,
    SessionUpdateRequest,
    ValidationSummaryOut,
    VersionCreateBlankRequest,
    VersionGenerateRequest,
    VersionStatusRequest,
    VersionSummaryOut,
)
from app.services.timetable_service import (
    generate_draft_version,
    get_version_heatmaps,
    get_version_session_counts,
    get_version_validation,
    restore_archived_version,
    serialize_version_sessions,
    split_practical_session,
    transition_version_status,
)

router = APIRouter(prefix="/timetable", tags=["timetable"])


def _to_version_out(v: ScheduleVersion, count: int) -> VersionSummaryOut:
    return VersionSummaryOut(
        id=v.id,
        term_id=v.term_id,
        name=v.name,
        status=v.status,
        is_blank=v.is_blank,
        parent_version_id=v.parent_version_id,
        notes=v.notes,
        created_by=v.created_by,
        created_at=v.created_at,
        published_at=v.published_at,
        session_count=count,
    )


@router.get("/versions", response_model=list[VersionSummaryOut])
def list_versions(
    term_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VersionSummaryOut]:
    q = db.query(ScheduleVersion)
    if term_id is not None:
        q = q.filter(ScheduleVersion.term_id == term_id)
    versions = q.order_by(ScheduleVersion.id.desc()).all()
    counts = get_version_session_counts(db, [v.id for v in versions])
    return [_to_version_out(v, counts.get(v.id, 0)) for v in versions]


@router.post("/versions/blank", response_model=VersionSummaryOut, status_code=status.HTTP_201_CREATED)
def create_blank_version(
    payload: VersionCreateBlankRequest,
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> VersionSummaryOut:
    """Create an entirely blank timetable version for Build from Scratch."""
    version = ScheduleVersion(
        term_id=payload.term_id,
        name=payload.name.strip(),
        status="DRAFT",
        is_blank=True,
        notes=payload.notes.strip(),
        created_by=current_user.username,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return _to_version_out(version, 0)


@router.post("/generate")
def generate_version(
    payload: VersionGenerateRequest,
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> dict:
    version, stats = generate_draft_version(
        db=db,
        term_id=payload.term_id,
        name=payload.name.strip(),
        created_by=current_user.username,
        division_ids=payload.division_ids,
        max_time_seconds=payload.max_time_seconds,
        random_seed=payload.random_seed,
    )
    db.add(
        AuditLog(
            actor_username=current_user.username,
            action="GENERATE_TIMETABLE",
            entity_type="schedule_version",
            entity_id=str(version.id),
        )
    )
    db.commit()
    return {
        "version": _to_version_out(version, stats["scheduled_count"]).model_dump(),
        "stats": stats,
    }


@router.patch("/versions/{version_id}/status", response_model=VersionSummaryOut)
def update_version_status(
    version_id: int,
    payload: VersionStatusRequest,
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> VersionSummaryOut:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    updated = transition_version_status(db, version, payload.status, payload.confirm_publish)
    db.add(
        AuditLog(
            actor_username=current_user.username,
            action=f"VERSION_STATUS_{payload.status}",
            entity_type="schedule_version",
            entity_id=str(version_id),
        )
    )
    db.commit()
    counts = get_version_session_counts(db, [updated.id])
    return _to_version_out(updated, counts.get(updated.id, 0))


@router.post("/versions/{version_id}/restore", response_model=VersionSummaryOut, status_code=status.HTTP_201_CREATED)
def restore_version(
    version_id: int,
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> VersionSummaryOut:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    restored = restore_archived_version(db, version, current_user.username)
    counts = get_version_session_counts(db, [restored.id])
    return _to_version_out(restored, counts.get(restored.id, 0))


@router.get("/versions/{version_id}/sessions", response_model=list[SessionOut])
def get_version_sessions(
    version_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SessionOut]:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    return [SessionOut(**row) for row in serialize_version_sessions(db, version_id)]


@router.post("/versions/{version_id}/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def add_session(
    version_id: int,
    payload: SessionCreateRequest,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> SessionOut:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    if version.status == "PUBLISHED":
        raise HTTPException(status_code=400, detail="Cannot edit a PUBLISHED version directly; create or restore a DRAFT")
    sess = ScheduledSession(
        version_id=version_id,
        division_id=payload.division_id,
        subject_id=payload.subject_id,
        faculty_id=payload.faculty_id,
        room_id=payload.room_id,
        practical_group_id=payload.practical_group_id,
        day_of_week=payload.day_of_week,
        start_period=payload.start_period,
        duration_periods=payload.duration_periods,
        session_type=payload.session_type,
        is_locked=payload.is_locked,
        custom_label=payload.custom_label,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    for row in serialize_version_sessions(db, version_id):
        if row["id"] == sess.id:
            return SessionOut(**row)
    raise HTTPException(status_code=404, detail="Session not found")


@router.patch("/versions/{version_id}/sessions/{session_id}", response_model=SessionOut)
def update_session(
    version_id: int,
    session_id: int,
    payload: SessionUpdateRequest,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> SessionOut:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    if version.status == "PUBLISHED":
        raise HTTPException(status_code=400, detail="Cannot edit a PUBLISHED version directly")

    sess = db.query(ScheduledSession).filter(
        ScheduledSession.id == session_id,
        ScheduledSession.version_id == version_id,
    ).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")

    updates = payload.model_dump(exclude_unset=True)
    move_sync = updates.pop("move_sync_group", True)

    if sess.is_locked and any(k in updates for k in ("day_of_week", "start_period", "room_id", "faculty_id")):
        raise HTTPException(status_code=400, detail="Locked session cannot be moved or reassigned until unlocked")

    # If moving a coordinated sync_group_id, move all unlocked siblings together
    if move_sync and sess.sync_group_id and ("day_of_week" in updates or "start_period" in updates):
        siblings = db.query(ScheduledSession).filter(
            ScheduledSession.version_id == version_id,
            ScheduledSession.sync_group_id == sess.sync_group_id,
        ).all()
        for sib in siblings:
            if not sib.is_locked:
                if "day_of_week" in updates:
                    sib.day_of_week = updates["day_of_week"]
                if "start_period" in updates:
                    sib.start_period = updates["start_period"]

    for k, v in updates.items():
        setattr(sess, k, v)
    db.commit()

    for row in serialize_version_sessions(db, version_id):
        if row["id"] == sess.id:
            return SessionOut(**row)
    raise HTTPException(status_code=404, detail="Session not found")


@router.delete("/versions/{version_id}/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    version_id: int,
    session_id: int,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> None:
    sess = db.query(ScheduledSession).filter(
        ScheduledSession.id == session_id,
        ScheduledSession.version_id == version_id,
    ).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if sess.is_locked:
        raise HTTPException(status_code=400, detail="Cannot delete a locked session")
    db.delete(sess)
    db.commit()


@router.post("/versions/{version_id}/sessions/{session_id}/split", response_model=list[SessionOut])
def split_session(
    version_id: int,
    session_id: int,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> list[SessionOut]:
    parts = split_practical_session(db, version_id, session_id)
    part_ids = {p.id for p in parts}
    return [SessionOut(**row) for row in serialize_version_sessions(db, version_id) if row["id"] in part_ids]


@router.get("/versions/{version_id}/validate", response_model=ValidationSummaryOut)
def validate_version(
    version_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ValidationSummaryOut:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    hard, soft = get_version_validation(db, version)
    return ValidationSummaryOut(
        version_id=version_id,
        hard_conflicts=[ConflictItemOut(**c.model_dump()) for c in hard],
        soft_warnings=[ConflictItemOut(**w.model_dump()) for w in soft],
        is_valid=len(hard) == 0,
    )


@router.get("/versions/{version_id}/heatmaps/classrooms", response_model=list[RoomHeatmapItemOut])
def get_classroom_heatmap(
    version_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoomHeatmapItemOut]:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    classroom_heatmap, _ = get_version_heatmaps(db, version)
    return [RoomHeatmapItemOut(**item) for item in classroom_heatmap]


@router.get("/versions/{version_id}/heatmaps/labs", response_model=list[RoomHeatmapItemOut])
def get_lab_heatmap(
    version_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoomHeatmapItemOut]:
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    _, lab_heatmap = get_version_heatmaps(db, version)
    return [RoomHeatmapItemOut(**item) for item in lab_heatmap]
