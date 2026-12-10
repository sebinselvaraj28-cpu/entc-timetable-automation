"""Timetable service: DB <-> Engine adapter, version lifecycle, editing, and heatmaps."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.engine.contracts import (
    EngineConfig,
    EngineDivision,
    EngineFaculty,
    EngineInput,
    EngineLoadItem,
    EngineRoom,
    EngineSessionSnapshot,
)
from app.engine.solver import solve_timetable
from app.engine.validator import compute_room_heatmap, validate_sessions
from app.models.academic import (
    AcademicLoad,
    BatchGroup,
    Division,
    Faculty,
    Room,
    Subject,
)
from app.models.schedule import ScheduledSession, ScheduleVersion, UnscheduledLoad


def _build_engine_context(db: Session, term_id: int, division_ids: list[int] | None = None):
    rooms = db.query(Room).order_by(Room.code).all()
    divs_q = db.query(Division).filter(Division.term_id == term_id)
    if division_ids:
        divs_q = divs_q.filter(Division.id.in_(division_ids))
    divisions = divs_q.order_by(Division.id).all()
    batches = db.query(BatchGroup).all()
    batches_by_div: dict[int, list[int]] = {}
    batch_names: dict[int, str] = {}
    for b in batches:
        batches_by_div.setdefault(b.division_id, []).append(b.id)
        batch_names[b.id] = b.name

    facs = db.query(Faculty).filter(Faculty.active.is_(True)).all()
    subjs = {s.id: s for s in db.query(Subject).all()}
    loads_q = db.query(AcademicLoad).filter(AcademicLoad.term_id == term_id, AcademicLoad.active.is_(True))
    if division_ids:
        loads_q = loads_q.filter(AcademicLoad.division_id.in_(division_ids))
    loads = loads_q.all()

    eng_rooms = [EngineRoom(id=r.id, code=r.code, name=r.name, room_type=r.room_type, active=r.active) for r in rooms]
    eng_divs = [
        EngineDivision(
            id=d.id,
            name=d.name,
            home_room_id=d.home_room_id,
            batch_ids=batches_by_div.get(d.id, []),
        )
        for d in divisions
    ]
    fac_map = {f.id: f for f in facs}
    eng_facs = [
        EngineFaculty(
            id=f.id,
            code=f.code,
            is_external=f.is_external,
            max_weekly_hours=f.max_weekly_hours,
            max_daily_hours=f.max_daily_hours,
            blocked_slots=[(c.day_of_week, c.period_no) for c in f.commitments if c.commitment_type == "BLOCKED_SLOT" and c.day_of_week is not None and c.period_no is not None],
            unavailable_days=[c.day_of_week for c in f.commitments if c.commitment_type == "UNAVAILABLE_DAY" and c.day_of_week is not None],
        )
        for f in facs
    ]

    eng_loads: list[EngineLoadItem] = []
    for ld in loads:
        subj = subjs.get(ld.subject_id)
        if not subj or subj.is_archived:
            continue
        fac = fac_map.get(ld.faculty_id) if ld.faculty_id else None
        try:
            gids = json.loads(ld.group_ids_json or "[]")
        except ValueError:
            gids = []
        eng_loads.append(
            EngineLoadItem(
                load_id=ld.id,
                division_id=ld.division_id,
                subject_id=ld.subject_id,
                subject_short_name=subj.short_name,
                faculty_id=ld.faculty_id,
                faculty_code=fac.code if fac else "NONE",
                faculty_is_external=fac.is_external if fac else True,
                session_type=ld.session_type,
                weekly_hours=ld.weekly_hours,
                block_size=ld.block_size,
                group_ids=gids,
                preferred_room_id=ld.preferred_room_id,
                batch_scheduling_mode=subj.batch_scheduling_mode,
                is_mandatory=ld.is_mandatory,
            )
        )

    return eng_divs, eng_rooms, eng_facs, eng_loads, batch_names, subjs, fac_map, {r.id: r for r in rooms}


def _sessions_to_snapshots(db: Session, version_id: int) -> list[EngineSessionSnapshot]:
    rows = db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all()
    facs = {f.id: f for f in db.query(Faculty).all()}
    subjs = {s.id: s for s in db.query(Subject).all()}
    rooms = {r.id: r for r in db.query(Room).all()}
    snaps: list[EngineSessionSnapshot] = []
    for s in rows:
        fac = facs.get(s.faculty_id) if s.faculty_id else None
        subj = subjs.get(s.subject_id) if s.subject_id else None
        room = rooms.get(s.room_id) if s.room_id else None
        snaps.append(
            EngineSessionSnapshot(
                session_id=s.id,
                load_id=s.load_id,
                division_id=s.division_id,
                subject_id=s.subject_id,
                subject_short_name=subj.short_name if subj else "",
                faculty_id=s.faculty_id,
                faculty_code=fac.code if fac else "NONE",
                faculty_is_external=fac.is_external if fac else True,
                room_id=s.room_id,
                room_code=room.code if room else "",
                practical_group_id=s.practical_group_id,
                day_of_week=s.day_of_week,
                start_period=s.start_period,
                duration_periods=s.duration_periods,
                session_type=s.session_type,
                is_locked=s.is_locked,
                sync_group_id=s.sync_group_id,
                split_group_id=s.split_group_id,
                split_part_index=s.split_part_index,
                custom_label=s.custom_label,
            )
        )
    return snaps


def generate_draft_version(
    db: Session,
    term_id: int,
    name: str,
    created_by: str,
    division_ids: list[int] | None = None,
    max_time_seconds: float = 20.0,
    random_seed: int = 42,
) -> tuple[ScheduleVersion, dict]:
    eng_divs, eng_rooms, eng_facs, eng_loads, _, _, _, _ = _build_engine_context(db, term_id, division_ids)
    out = solve_timetable(
        EngineInput(
            divisions=eng_divs,
            rooms=eng_rooms,
            faculty=eng_facs,
            loads=eng_loads,
            config=EngineConfig(max_time_seconds=min(max_time_seconds, 20.0), random_seed=random_seed),
        )
    )

    version = ScheduleVersion(
        term_id=term_id,
        name=name,
        status="DRAFT",
        is_blank=False,
        created_by=created_by,
        notes=f"Auto-generated ({out.status_label}) in {out.solve_time_ms}ms",
    )
    db.add(version)
    db.flush()

    for snap in out.sessions:
        db.add(
            ScheduledSession(
                version_id=version.id,
                load_id=snap.load_id,
                division_id=snap.division_id,
                subject_id=snap.subject_id,
                faculty_id=snap.faculty_id,
                room_id=snap.room_id,
                practical_group_id=snap.practical_group_id,
                day_of_week=snap.day_of_week,
                start_period=snap.start_period,
                duration_periods=snap.duration_periods,
                session_type=snap.session_type,
                is_locked=snap.is_locked,
                sync_group_id=snap.sync_group_id,
                split_group_id=snap.split_group_id,
                split_part_index=snap.split_part_index,
                custom_label=snap.custom_label,
            )
        )

    div_names = {d.id: d.name for d in eng_divs}
    for u in out.unscheduled:
        db.add(
            UnscheduledLoad(
                version_id=version.id,
                load_id=u.load_id,
                division_name=div_names.get(u.division_id, ""),
                subject_short_name=u.subject_short_name,
                session_type=u.session_type,
                missing_hours=u.missing_hours,
                reason=u.reason,
            )
        )

    db.commit()
    db.refresh(version)
    return version, {
        "feasible": out.feasible,
        "status_label": out.status_label,
        "solve_time_ms": out.solve_time_ms,
        "scheduled_count": len(out.sessions),
        "unscheduled_count": len(out.unscheduled),
    }


def transition_version_status(
    db: Session,
    version: ScheduleVersion,
    target_status: str,
    confirm_publish: bool = False,
) -> ScheduleVersion:
    if target_status == "PUBLISHED":
        if not confirm_publish:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Publishing requires explicit confirmation (confirm_publish=true).",
            )
        # Archive previous published version for the same term instead of deleting
        db.query(ScheduleVersion).filter(
            ScheduleVersion.term_id == version.term_id,
            ScheduleVersion.status == "PUBLISHED",
            ScheduleVersion.id != version.id,
        ).update({"status": "ARCHIVED"}, synchronize_session=False)
        version.published_at = datetime.now(timezone.utc)

    version.status = target_status
    db.commit()
    db.refresh(version)
    return version


def restore_archived_version(db: Session, source_version: ScheduleVersion, created_by: str) -> ScheduleVersion:
    """Safely restore an archived or prior version as a new DRAFT without overwriting published."""
    restored = ScheduleVersion(
        term_id=source_version.term_id,
        name=f"{source_version.name} (Restored)",
        status="DRAFT",
        is_blank=source_version.is_blank,
        parent_version_id=source_version.id,
        created_by=created_by,
        notes=f"Restored from version #{source_version.id}",
    )
    db.add(restored)
    db.flush()

    for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == source_version.id).all():
        db.add(
            ScheduledSession(
                version_id=restored.id,
                load_id=s.load_id,
                division_id=s.division_id,
                subject_id=s.subject_id,
                faculty_id=s.faculty_id,
                room_id=s.room_id,
                practical_group_id=s.practical_group_id,
                day_of_week=s.day_of_week,
                start_period=s.start_period,
                duration_periods=s.duration_periods,
                session_type=s.session_type,
                is_locked=s.is_locked,
                sync_group_id=s.sync_group_id,
                split_group_id=s.split_group_id,
                split_part_index=s.split_part_index,
                custom_label=s.custom_label,
            )
        )
    db.commit()
    db.refresh(restored)
    return restored


def serialize_version_sessions(db: Session, version_id: int) -> list[dict]:
    rows = db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(
        ScheduledSession.day_of_week, ScheduledSession.start_period, ScheduledSession.division_id
    ).all()
    divs = {d.id: d for d in db.query(Division).all()}
    subjs = {s.id: s for s in db.query(Subject).all()}
    facs = {f.id: f for f in db.query(Faculty).all()}
    rooms = {r.id: r for r in db.query(Room).all()}
    batches = {b.id: b for b in db.query(BatchGroup).all()}

    out: list[dict] = []
    for s in rows:
        div = divs.get(s.division_id)
        subj = subjs.get(s.subject_id) if s.subject_id else None
        fac = facs.get(s.faculty_id) if s.faculty_id else None
        room = rooms.get(s.room_id) if s.room_id else None
        batch = batches.get(s.practical_group_id) if s.practical_group_id else None
        out.append(
            {
                "id": s.id,
                "version_id": s.version_id,
                "load_id": s.load_id,
                "division_id": s.division_id,
                "division_name": div.name if div else "",
                "subject_id": s.subject_id,
                "subject_code": subj.code if subj else "",
                "subject_name": subj.name if subj else (s.custom_label or ""),
                "subject_short_name": subj.short_name if subj else (s.custom_label or "CUSTOM"),
                "faculty_id": s.faculty_id,
                "faculty_code": fac.code if fac else "NONE",
                "faculty_color": fac.color_hex if fac else "#64748B",
                "room_id": s.room_id,
                "room_code": room.code if room else "",
                "practical_group_id": s.practical_group_id,
                "practical_group_name": batch.name if batch else None,
                "day_of_week": s.day_of_week,
                "start_period": s.start_period,
                "duration_periods": s.duration_periods,
                "session_type": s.session_type,
                "is_locked": s.is_locked,
                "sync_group_id": s.sync_group_id,
                "split_group_id": s.split_group_id,
                "split_part_index": s.split_part_index,
                "custom_label": s.custom_label,
            }
        )
    return out


def split_practical_session(db: Session, version_id: int, session_id: int) -> list[ScheduledSession]:
    """Split a 2-period practical block into two linked 1-period sessions (1+1)."""
    sess = db.query(ScheduledSession).filter(
        ScheduledSession.id == session_id,
        ScheduledSession.version_id == version_id,
    ).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if sess.is_locked:
        raise HTTPException(status_code=400, detail="Cannot split a locked session")
    if sess.duration_periods < 2:
        raise HTTPException(status_code=400, detail="Only multi-period blocks can be split")

    split_tag = f"split-{uuid.uuid4().hex[:8]}"
    first_dur = 1
    second_dur = sess.duration_periods - 1
    sess.duration_periods = first_dur
    sess.split_group_id = split_tag
    sess.split_part_index = 1

    part2 = ScheduledSession(
        version_id=sess.version_id,
        load_id=sess.load_id,
        division_id=sess.division_id,
        subject_id=sess.subject_id,
        faculty_id=sess.faculty_id,
        room_id=sess.room_id,
        practical_group_id=sess.practical_group_id,
        day_of_week=sess.day_of_week,
        start_period=sess.start_period + 1,
        duration_periods=second_dur,
        session_type=sess.session_type,
        is_locked=False,
        sync_group_id=sess.sync_group_id,
        split_group_id=split_tag,
        split_part_index=2,
        custom_label=sess.custom_label,
    )
    db.add(part2)
    db.commit()
    db.refresh(sess)
    db.refresh(part2)
    return [sess, part2]


def get_version_heatmaps(db: Session, version: ScheduleVersion) -> tuple[list[dict], list[dict]]:
    eng_divs, eng_rooms, _, _, batch_names, _, _, _ = _build_engine_context(db, version.term_id)
    snaps = _sessions_to_snapshots(db, version.id)
    classroom_heatmap = compute_room_heatmap(snaps, eng_rooms, eng_divs, "CLASSROOM", batch_names)
    lab_heatmap = compute_room_heatmap(snaps, eng_rooms, eng_divs, "LAB", batch_names)
    return classroom_heatmap, lab_heatmap


def get_version_validation(db: Session, version: ScheduleVersion) -> tuple[list, list]:
    eng_divs, eng_rooms, _, _, _, _, _, _ = _build_engine_context(db, version.term_id)
    snaps = _sessions_to_snapshots(db, version.id)
    return validate_sessions(snaps, eng_divs, eng_rooms)


def get_version_session_counts(db: Session, version_ids: list[int]) -> dict[int, int]:
    if not version_ids:
        return {}
    rows = (
        db.query(ScheduledSession.version_id, func.count(ScheduledSession.id))
        .filter(ScheduledSession.version_id.in_(version_ids))
        .group_by(ScheduledSession.version_id)
        .all()
    )
    return {vid: cnt for vid, cnt in rows}
