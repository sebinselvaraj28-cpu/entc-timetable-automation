"""Interactive timetable editing: coordinated lab moves, 1+1 practical split/merge, locks, and Undo/Redo."""
from __future__ import annotations

import json
import uuid
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.engine.contracts import MoveValidationResult, SolverSessionSnapshot, ValidationNotification
from app.engine.solver import find_nearest_feasible_alternatives, solve_cascading_move, solve_conflict_resolution
from app.engine.validator import compute_unscheduled_items, evaluate_move_impact, validate_schedule
from app.models.academic import Faculty, Room, Subject
from app.models.schedule import ScheduleCommandHistory, ScheduleVersion, ScheduledSession
from app.models.system import AuditLog, SystemSetting
from app.schemas import (
    BatchLockRequest,
    MergePracticalRequest,
    MoveSessionRequest,
    ResolveConflictRequest,
    SplitPracticalRequest,
)
from app.services.scheduler_bridge import build_solver_input_from_db


def _serialize_version_sessions(sessions: list[ScheduledSession]) -> list[dict]:
    return [
        {
            "requirement_id": s.requirement_id,
            "faculty_id": s.faculty_id,
            "secondary_faculty_id": s.secondary_faculty_id,
            "display_faculty_code": s.display_faculty_code,
            "subject_id": s.subject_id,
            "division_id": s.division_id,
            "practical_group_id": s.practical_group_id,
            "room_id": s.room_id,
            "day_of_week": s.day_of_week,
            "start_period": s.start_period,
            "duration_periods": s.duration_periods,
            "session_type": s.session_type,
            "is_locked": s.is_locked,
            "is_provisional": s.is_provisional,
            "attribution_status": s.attribution_status,
            "sync_group_id": s.sync_group_id,
            "split_group_id": s.split_group_id,
            "split_part_index": s.split_part_index,
            "custom_label": s.custom_label,
            "notes": s.notes,
        }
        for s in sessions
    ]


def _restore_version_sessions(db: Session, version_id: int, snapshot_list: list[dict]) -> None:
    db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).delete()
    db.flush()
    for item in snapshot_list:
        db.add(
            ScheduledSession(
                version_id=version_id,
                requirement_id=item.get("requirement_id"),
                faculty_id=item.get("faculty_id"),
                secondary_faculty_id=item.get("secondary_faculty_id"),
                display_faculty_code=item["display_faculty_code"],
                subject_id=item.get("subject_id"),
                division_id=item["division_id"],
                practical_group_id=item.get("practical_group_id"),
                room_id=item["room_id"],
                day_of_week=item["day_of_week"],
                start_period=item["start_period"],
                duration_periods=item.get("duration_periods", 1),
                session_type=item["session_type"],
                is_locked=bool(item.get("is_locked", False)),
                is_provisional=bool(item.get("is_provisional", False)),
                attribution_status=item.get("attribution_status", "CONFIRMED"),
                sync_group_id=item.get("sync_group_id"),
                split_group_id=item.get("split_group_id"),
                split_part_index=item.get("split_part_index"),
                custom_label=item.get("custom_label"),
                notes=item.get("notes", ""),
            )
        )
    db.flush()


def record_command_history(
    db: Session,
    *,
    term_id: int,
    version_id: int,
    action_type: str,
    summary: str,
    before_snapshot: list[dict],
    after_snapshot: list[dict],
    actor_username: str,
    actor_role: str,
) -> None:
    """Append command to persistent Undo/Redo stack and clear superseded redo entries."""
    db.query(ScheduleCommandHistory).filter(
        ScheduleCommandHistory.version_id == version_id,
        ScheduleCommandHistory.is_undone.is_(True),
    ).delete()
    db.add(
        ScheduleCommandHistory(
            term_id=term_id,
            version_id=version_id,
            action_type=action_type,
            summary=summary,
            before_snapshot_json=json.dumps(before_snapshot),
            after_snapshot_json=json.dumps(after_snapshot),
            is_undone=False,
            actor_username=actor_username,
        )
    )
    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action=action_type,
            entity_type="ScheduleVersion",
            entity_id=str(version_id),
            details_json=json.dumps({"summary": summary}),
        )
    )


def _refresh_version_counters(db: Session, version: ScheduleVersion) -> None:
    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version.id, locked_only=False
    )
    unsched = compute_unscheduled_items(solver_input, solver_input.baseline_sessions)
    report = validate_schedule(solver_input, solver_input.baseline_sessions, unsched)
    version.hard_conflicts_count = len(report.hard_conflicts)


def _find_coordinated_siblings(
    all_sessions: list[ScheduledSession],
    target: ScheduledSession,
    db: Session | None = None,
) -> list[ScheduledSession]:
    """Identify all batch sessions belonging to the same coordinated practical block."""
    if target.session_type != "PRACTICAL":
        return [target]
    if db is not None and target.subject_id is not None:
        subj = db.query(Subject).filter(Subject.id == target.subject_id).first()
        if subj and (getattr(subj, "batch_scheduling_mode", "COORDINATED") or "COORDINATED").upper() == "INDEPENDENT":
            return [target]
    if target.sync_group_id:
        matches = [
            s
            for s in all_sessions
            if s.sync_group_id == target.sync_group_id
            and s.day_of_week == target.day_of_week
            and s.start_period == target.start_period
            and (target.split_part_index is None or s.split_part_index == target.split_part_index)
        ]
        if matches:
            return matches
    if db is not None:
        indep_ids = {
            s.id
            for s in db.query(Subject)
            .filter(Subject.batch_scheduling_mode == "INDEPENDENT")
            .all()
        }
    else:
        indep_ids = set()
    matches = [
        s
        for s in all_sessions
        if s.division_id == target.division_id
        and s.day_of_week == target.day_of_week
        and s.start_period == target.start_period
        and s.duration_periods == target.duration_periods
        and s.session_type == "PRACTICAL"
        and s.subject_id not in indep_ids
    ]
    return matches or [target]


def validate_or_apply_move(
    db: Session,
    version_id: int,
    payload: MoveSessionRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Validate (dry-run) or atomically execute a session / coordinated-lab move."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession)
        .filter(ScheduledSession.version_id == version_id)
        .order_by(ScheduledSession.id)
        .all()
    )
    target = next((s for s in all_sessions if s.id == payload.session_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="ScheduledSession not found")

    moving_rows = (
        _find_coordinated_siblings(all_sessions, target, db=db)
        if payload.move_coordinated and target.session_type == "PRACTICAL"
        else [target]
    )
    moving_ids = {m.id for m in moving_rows}
    assign_none = bool(
        payload.display_faculty_code is not None
        and payload.display_faculty_code.strip().upper() == "NONE"
        and payload.faculty_id is None
    )

    locked_violation_msg: str | None = None
    locked_items = [m for m in moving_rows if m.is_locked]
    if locked_items:
        slot_changed = (
            (payload.day_of_week is not None and payload.day_of_week != target.day_of_week)
            or (payload.start_period is not None and payload.start_period != target.start_period)
            or (payload.room_id is not None and payload.room_id != target.room_id)
            or (payload.faculty_id is not None and payload.faculty_id != target.faculty_id)
            or (assign_none and (target.faculty_id is not None or (target.display_faculty_code or "") != "NONE"))
        )
        if slot_changed:
            locked_violation_msg = (
                f"Session #{target.id} ({target.display_faculty_code}) is LOCKED and cannot be moved or reassigned until unlocked."
            )

    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    if solver_input.config.entire_p7_locked and locked_violation_msg is None:
        touches_p7 = (
            payload.start_period == 7
            or any(m.start_period == 7 for m in moving_rows)
        )
        if touches_p7:
            locked_violation_msg = "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before moving P7 sessions."
    rooms_by_id = {r.id: r for r in db.query(Room).all()}
    fac_by_id = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == version.term_id).all()}

    new_room = rooms_by_id.get(payload.room_id) if payload.room_id is not None else None
    if payload.room_id is not None and not new_room:
        raise HTTPException(status_code=404, detail="Target room not found")
    new_fac = fac_by_id.get(payload.faculty_id) if payload.faculty_id is not None else None
    if payload.faculty_id is not None and not new_fac:
        raise HTTPException(status_code=404, detail="Target faculty not found")

    candidate_snaps: list[SolverSessionSnapshot] = []
    for snap in solver_input.baseline_sessions:
        upd = snap.model_copy()
        if snap.session_id in moving_ids:
            if payload.day_of_week is not None:
                upd.day_of_week = payload.day_of_week
            if payload.start_period is not None:
                upd.start_period = payload.start_period
            if new_room is not None and (not payload.move_coordinated or len(moving_rows) == 1):
                upd.room_id = new_room.id
                upd.room_code = new_room.code
            if not payload.move_coordinated or len(moving_rows) == 1:
                if assign_none:
                    upd.faculty_id = None
                    upd.secondary_faculty_id = None
                    upd.display_faculty_code = "NONE"
                elif new_fac is not None:
                    upd.faculty_id = new_fac.id
                    upd.secondary_faculty_id = None
                    upd.display_faculty_code = new_fac.code
        candidate_snaps.append(upd)

    day_txt = ["MON", "TUE", "WED", "THU", "FRI"][
        payload.day_of_week if payload.day_of_week is not None else target.day_of_week
    ]
    per_txt = f"P{payload.start_period if payload.start_period is not None else target.start_period}"
    t_day = payload.day_of_week if payload.day_of_week is not None else target.day_of_week
    t_period = payload.start_period if payload.start_period is not None else target.start_period

    validation = evaluate_move_impact(
        solver_input,
        solver_input.baseline_sessions,
        candidate_snaps,
        locked_violation_msg=locked_violation_msg,
        summary_context=f"{target.division_name if hasattr(target, 'division_name') else ''} {day_txt} {per_txt} ({len(moving_rows)} block(s))",
    )

    if locked_violation_msg:
        validation.category = "IMPOSSIBLE"
        validation.requires_cascade = False
        if payload.dry_run:
            return {
                "validation": validation.model_dump(),
                "moved_session_ids": list(moving_ids),
                "coordinated_count": len(moving_rows),
            }
        raise HTTPException(
            status_code=409,
            detail={
                "message": validation.summary_message,
                "conflicts": [e.explanation for e in validation.hard_errors],
                "validation": validation.model_dump(),
            },
        )

    if validation.allowed:
        validation.category = "DIRECT_VALID"
        validation.requires_cascade = False
        if payload.dry_run:
            return {
                "validation": validation.model_dump(),
                "moved_session_ids": list(moving_ids),
                "coordinated_count": len(moving_rows),
            }

        before_snap = _serialize_version_sessions(all_sessions)
        for row in moving_rows:
            if payload.day_of_week is not None:
                row.day_of_week = payload.day_of_week
            if payload.start_period is not None:
                row.start_period = payload.start_period
            if new_room is not None and (not payload.move_coordinated or len(moving_rows) == 1):
                row.room_id = new_room.id
            if not payload.move_coordinated or len(moving_rows) == 1:
                if assign_none:
                    row.faculty_id = None
                    row.secondary_faculty_id = None
                    row.display_faculty_code = "NONE"
                elif new_fac is not None:
                    row.faculty_id = new_fac.id
                    row.secondary_faculty_id = None
                    row.display_faculty_code = new_fac.code

        db.flush()
        after_snap = _serialize_version_sessions(
            db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
        )
        record_command_history(
            db,
            term_id=version.term_id,
            version_id=version.id,
            action_type="MOVE_LAB_BLOCK" if len(moving_rows) > 1 else "MOVE_SESSION",
            summary=f"Moved {len(moving_rows)} session(s) to {day_txt} {per_txt}",
            before_snapshot=before_snap,
            after_snapshot=after_snap,
            actor_username=actor_username,
            actor_role=actor_role,
        )
        _refresh_version_counters(db, version)
        db.commit()
        return {
            "validation": validation.model_dump(),
            "moved_session_ids": list(moving_ids),
            "coordinated_count": len(moving_rows),
        }

    # Direct move encountered conflict(s) -> attempt intelligent cascading rearrangement when enabled
    if payload.allow_cascade:
        ok_cascade, cascaded_snaps, cascade_diffs, cascade_msg = solve_cascading_move(
            solver_input,
            solver_input.baseline_sessions,
            moving_ids,
            t_day,
            t_period,
            target_room_id=payload.room_id,
            target_faculty_id=payload.faculty_id,
            clear_faculty=assign_none,
            target_display_faculty_code="NONE" if assign_none else payload.display_faculty_code,
            move_coordinated=payload.move_coordinated,
        )
        if ok_cascade:
            casc_val = evaluate_move_impact(
                solver_input,
                solver_input.baseline_sessions,
                cascaded_snaps,
                summary_context=cascade_msg,
            )
            if casc_val.allowed:
                casc_val.category = "CASCADE_REQUIRED"
                casc_val.requires_cascade = True
                casc_val.cascade_diff = cascade_diffs
                casc_val.cascade_moved_count = len(cascade_diffs)
                casc_val.summary_message = cascade_msg

                if payload.dry_run:
                    return {
                        "validation": casc_val.model_dump(),
                        "moved_session_ids": [d.session_id for d in cascade_diffs if d.session_id is not None],
                        "coordinated_count": len(moving_rows),
                    }

                before_snap = _serialize_version_sessions(all_sessions)
                row_by_id = {r.id: r for r in all_sessions}
                for snap in cascaded_snaps:
                    if snap.session_id and snap.session_id in row_by_id:
                        rw = row_by_id[snap.session_id]
                        rw.day_of_week = snap.day_of_week
                        rw.start_period = snap.start_period
                        rw.room_id = snap.room_id
                        rw.faculty_id = snap.faculty_id
                        rw.secondary_faculty_id = snap.secondary_faculty_id
                        rw.display_faculty_code = snap.display_faculty_code

                db.flush()
                after_snap = _serialize_version_sessions(
                    db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
                )
                record_command_history(
                    db,
                    term_id=version.term_id,
                    version_id=version.id,
                    action_type="CASCADED_MOVE",
                    summary=f"Cascading move to {day_txt} {per_txt} ({len(cascade_diffs)} block(s) rearranged)",
                    before_snapshot=before_snap,
                    after_snapshot=after_snap,
                    actor_username=actor_username,
                    actor_role=actor_role,
                )
                _refresh_version_counters(db, version)
                db.commit()
                return {
                    "validation": casc_val.model_dump(),
                    "moved_session_ids": [d.session_id for d in cascade_diffs if d.session_id is not None],
                    "coordinated_count": len(moving_rows),
                }

        # Cascade impossible -> compute closest feasible alternative arrangements
        alts = find_nearest_feasible_alternatives(
            solver_input,
            solver_input.baseline_sessions,
            moving_ids,
            t_day,
            t_period,
            move_coordinated=payload.move_coordinated,
        )
        validation.category = "IMPOSSIBLE"
        validation.requires_cascade = False
        validation.alternatives = alts
        if not validation.hard_errors:
            validation.summary_message = cascade_msg
    else:
        validation.category = "IMPOSSIBLE"
        validation.requires_cascade = False

    if payload.dry_run:
        return {
            "validation": validation.model_dump(),
            "moved_session_ids": list(moving_ids),
            "coordinated_count": len(moving_rows),
        }

    raise HTTPException(
        status_code=409,
        detail={
            "message": validation.summary_message,
            "conflicts": [e.explanation for e in validation.hard_errors],
            "validation": validation.model_dump(),
        },
    )


def split_practical_session(
    db: Session,
    version_id: int,
    payload: SplitPracticalRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Split a 2-hour practical (or coordinated practical block) into two linked 1-hour segments (1+1)."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    target = next((s for s in all_sessions if s.id == payload.session_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="ScheduledSession not found")
    if target.session_type != "PRACTICAL" or target.duration_periods != 2:
        raise HTTPException(status_code=400, detail="Only 2-hour practical blocks can be split into 1+1 segments")
    if payload.part1_day == payload.part2_day and payload.part1_period == payload.part2_period:
        raise HTTPException(status_code=400, detail="Part 1 and Part 2 cannot occupy the same day and period")

    rows_to_split = _find_coordinated_siblings(all_sessions, target, db=db) if payload.split_coordinated else [target]
    split_ids = {r.id for r in rows_to_split}
    locked_violation_msg = (
        "Cannot split locked practical block into 1+1 segments until unlocked."
        if any(r.is_locked for r in rows_to_split)
        else None
    )

    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    if solver_input.config.entire_p7_locked and locked_violation_msg is None:
        touches_p7 = (
            payload.start_period == 7
            or any(m.start_period == 7 for m in moving_rows)
        )
        if touches_p7:
            locked_violation_msg = "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before moving P7 sessions."
    rooms_by_id = {r.id: r for r in db.query(Room).all()}
    sync_uid = f"sync_{uuid.uuid4().hex[:10]}"

    candidate_snaps: list[SolverSessionSnapshot] = []
    pair_map: dict[int, str] = {}
    for snap in solver_input.baseline_sessions:
        if snap.session_id not in split_ids:
            candidate_snaps.append(snap.model_copy())
        else:
            sg_id = f"split_{uuid.uuid4().hex[:10]}"
            pair_map[snap.session_id] = sg_id
            r1_id = payload.part1_room_id if (payload.part1_room_id and len(rows_to_split) == 1) else snap.room_id
            r2_id = payload.part2_room_id if (payload.part2_room_id and len(rows_to_split) == 1) else snap.room_id
            r1_code = rooms_by_id[r1_id].code if r1_id in rooms_by_id else snap.room_code
            r2_code = rooms_by_id[r2_id].code if r2_id in rooms_by_id else snap.room_code

            p1 = snap.model_copy(
                update={
                    "day_of_week": payload.part1_day,
                    "start_period": payload.part1_period,
                    "duration_periods": 1,
                    "room_id": r1_id,
                    "room_code": r1_code,
                    "sync_group_id": sync_uid,
                    "split_group_id": sg_id,
                    "split_part_index": 1,
                }
            )
            p2 = snap.model_copy(
                update={
                    "session_id": None,
                    "day_of_week": payload.part2_day,
                    "start_period": payload.part2_period,
                    "duration_periods": 1,
                    "room_id": r2_id,
                    "room_code": r2_code,
                    "sync_group_id": sync_uid,
                    "split_group_id": sg_id,
                    "split_part_index": 2,
                }
            )
            candidate_snaps.extend([p1, p2])

    validation = evaluate_move_impact(
        solver_input,
        solver_input.baseline_sessions,
        candidate_snaps,
        locked_violation_msg=locked_violation_msg,
        summary_context=f"Split 1+1 practical ({len(rows_to_split)} batch(es))",
    )

    if payload.dry_run:
        return {"validation": validation.model_dump(), "sync_group_id": sync_uid, "split_count": len(rows_to_split)}

    if not validation.allowed:
        raise HTTPException(
            status_code=409,
            detail={"message": validation.summary_message, "conflicts": [e.explanation for e in validation.hard_errors], "validation": validation.model_dump()},
        )

    before_snap = _serialize_version_sessions(all_sessions)
    for row in rows_to_split:
        sg_id = pair_map[row.id]
        r1_id = payload.part1_room_id if (payload.part1_room_id and len(rows_to_split) == 1) else row.room_id
        r2_id = payload.part2_room_id if (payload.part2_room_id and len(rows_to_split) == 1) else row.room_id
        row.day_of_week = payload.part1_day
        row.start_period = payload.part1_period
        row.duration_periods = 1
        row.room_id = r1_id
        row.sync_group_id = sync_uid
        row.split_group_id = sg_id
        row.split_part_index = 1

        db.add(
            ScheduledSession(
                version_id=version.id,
                requirement_id=row.requirement_id,
                faculty_id=row.faculty_id,
                secondary_faculty_id=row.secondary_faculty_id,
                display_faculty_code=row.display_faculty_code,
                subject_id=row.subject_id,
                division_id=row.division_id,
                practical_group_id=row.practical_group_id,
                room_id=r2_id,
                day_of_week=payload.part2_day,
                start_period=payload.part2_period,
                duration_periods=1,
                session_type=row.session_type,
                is_locked=row.is_locked,
                is_provisional=row.is_provisional,
                attribution_status=row.attribution_status,
                sync_group_id=sync_uid,
                split_group_id=sg_id,
                split_part_index=2,
                notes=row.notes,
            )
        )

    db.flush()
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="SPLIT_PRACTICAL",
        summary=f"Split {len(rows_to_split)} practical(s) into 1+1 segments",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    _refresh_version_counters(db, version)
    db.commit()
    return {"validation": validation.model_dump(), "sync_group_id": sync_uid, "split_count": len(rows_to_split)}


def merge_practical_session(
    db: Session,
    version_id: int,
    payload: MergePracticalRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Merge linked 1+1 split segments back into a continuous 2-hour practical block."""
    if payload.target_start_period not in (1, 3, 5):
        raise HTTPException(status_code=400, detail="Merged 2-hour practical must start at P1, P3, or P5")

    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    sample = next((s for s in all_sessions if s.split_group_id == payload.split_group_id), None)
    if not sample:
        raise HTTPException(status_code=404, detail="Split practical group not found")

    if payload.merge_coordinated and sample.sync_group_id:
        matching_parts = [s for s in all_sessions if s.sync_group_id == sample.sync_group_id]
    else:
        matching_parts = [s for s in all_sessions if s.split_group_id == payload.split_group_id]

    locked_violation_msg = "Cannot merge locked split practical segments until unlocked." if any(p.is_locked for p in matching_parts) else None

    target_day = payload.target_day if payload.target_day is not None else sample.day_of_week
    by_split_group: dict[str, list[ScheduledSession]] = {}
    for mp in matching_parts:
        if mp.split_group_id:
            by_split_group.setdefault(mp.split_group_id, []).append(mp)

    drop_ids = {s.id for s in matching_parts}
    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    if solver_input.config.entire_p7_locked and locked_violation_msg is None:
        touches_p7 = (
            payload.start_period == 7
            or any(m.start_period == 7 for m in moving_rows)
        )
        if touches_p7:
            locked_violation_msg = "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before moving P7 sessions."
    rooms_by_id = {r.id: r for r in db.query(Room).all()}
    snap_by_id = {s.session_id: s for s in solver_input.baseline_sessions if s.session_id}

    candidate_snaps: list[SolverSessionSnapshot] = [
        s.model_copy() for s in solver_input.baseline_sessions if s.session_id not in drop_ids
    ]
    for sg_id, parts in by_split_group.items():
        part1 = sorted(parts, key=lambda x: x.split_part_index or 1)[0]
        base_s = snap_by_id[part1.id].model_copy()
        r_id = payload.target_room_id if (payload.target_room_id and len(by_split_group) == 1) else part1.room_id
        base_s.day_of_week = target_day
        base_s.start_period = payload.target_start_period
        base_s.duration_periods = 2
        base_s.room_id = r_id
        base_s.room_code = rooms_by_id[r_id].code if r_id in rooms_by_id else base_s.room_code
        base_s.split_group_id = None
        base_s.split_part_index = None
        candidate_snaps.append(base_s)

    validation = evaluate_move_impact(
        solver_input,
        solver_input.baseline_sessions,
        candidate_snaps,
        locked_violation_msg=locked_violation_msg,
        summary_context=f"Merged {len(by_split_group)} practical(s) into 2h block",
    )

    if payload.dry_run:
        return {"validation": validation.model_dump()}

    if not validation.allowed:
        raise HTTPException(
            status_code=409,
            detail={"message": validation.summary_message, "conflicts": [e.explanation for e in validation.hard_errors], "validation": validation.model_dump()},
        )

    before_snap = _serialize_version_sessions(all_sessions)
    for _, parts in by_split_group.items():
        ordered = sorted(parts, key=lambda x: x.split_part_index or 1)
        keep = ordered[0]
        keep.day_of_week = target_day
        keep.start_period = payload.target_start_period
        keep.duration_periods = 2
        if payload.target_room_id and len(by_split_group) == 1:
            keep.room_id = payload.target_room_id
        keep.split_group_id = None
        keep.split_part_index = None
        keep.sync_group_id = None
        for extra in ordered[1:]:
            db.delete(extra)

    db.flush()
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="MERGE_PRACTICAL",
        summary=f"Merged {len(by_split_group)} split practical(s) into 2h block",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    _refresh_version_counters(db, version)
    db.commit()
    return {"validation": validation.model_dump()}


def batch_toggle_lock(
    db: Session,
    version_id: int,
    payload: BatchLockRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Lock or unlock single, coordinated lab, or multi-selected sessions atomically."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    by_id = {s.id: s for s in all_sessions}
    before_snap = _serialize_version_sessions(all_sessions)

    target_ids: set[int] = set()
    for sid in payload.session_ids:
        s = by_id.get(sid)
        if not s:
            continue
        if payload.include_coordinated and s.session_type == "PRACTICAL":
            for sib in _find_coordinated_siblings(all_sessions, s, db=db):
                target_ids.add(sib.id)
        else:
            target_ids.add(s.id)

    if not payload.locked and any(by_id[tid].start_period == 7 for tid in target_ids):
        sc_row = db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first()
        if sc_row and sc_row.value_json:
            try:
                if json.loads(sc_row.value_json).get("p7_config", {}).get("entire_p7_locked", False):
                    raise HTTPException(
                        status_code=409,
                        detail="Entire P7 period is LOCKED (Option A). Unlock Entire P7 before unlocking individual P7 blocks.",
                    )
            except HTTPException:
                raise
            except (ValueError, TypeError):
                pass

    for tid in target_ids:
        by_id[tid].is_locked = payload.locked

    db.flush()
    after_snap = _serialize_version_sessions(all_sessions)
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="BATCH_LOCK" if payload.locked else "BATCH_UNLOCK",
        summary=f"{'Locked' if payload.locked else 'Unlocked'} {len(target_ids)} session(s)",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    db.commit()
    return {"updated_ids": sorted(target_ids), "locked": payload.locked}


def undo_version_command(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Revert the most recent non-undone modification on a version atomically."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    cmd = (
        db.query(ScheduleCommandHistory)
        .filter(ScheduleCommandHistory.version_id == version_id, ScheduleCommandHistory.is_undone.is_(False))
        .order_by(ScheduleCommandHistory.id.desc())
        .first()
    )
    if not cmd:
        raise HTTPException(status_code=400, detail="Nothing left to undo")

    snapshot = json.loads(cmd.before_snapshot_json)
    _restore_version_sessions(db, version_id, snapshot)
    cmd.is_undone = True
    _refresh_version_counters(db, version)
    db.add(
        AuditLog(
            term_id=version.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="UNDO_COMMAND",
            entity_type="ScheduleCommandHistory",
            entity_id=str(cmd.id),
            details_json=json.dumps({"reverted_action": cmd.action_type, "summary": cmd.summary}),
        )
    )
    db.commit()
    return {"undone_command_id": cmd.id, "summary": cmd.summary}


def redo_version_command(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Re-apply the earliest undone command on a version atomically."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    cmd = (
        db.query(ScheduleCommandHistory)
        .filter(ScheduleCommandHistory.version_id == version_id, ScheduleCommandHistory.is_undone.is_(True))
        .order_by(ScheduleCommandHistory.id.asc())
        .first()
    )
    if not cmd:
        raise HTTPException(status_code=400, detail="Nothing left to redo")

    snapshot = json.loads(cmd.after_snapshot_json)
    _restore_version_sessions(db, version_id, snapshot)
    cmd.is_undone = False
    _refresh_version_counters(db, version)
    db.add(
        AuditLog(
            term_id=version.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="REDO_COMMAND",
            entity_type="ScheduleCommandHistory",
            entity_id=str(cmd.id),
            details_json=json.dumps({"reapplied_action": cmd.action_type, "summary": cmd.summary}),
        )
    )
    db.commit()
    return {"redone_command_id": cmd.id, "summary": cmd.summary}


def resolve_conflict_sessions(
    db: Session,
    version_id: int,
    payload: ResolveConflictRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Preview (dry-run) or commit conflict-free rearrangement for an existing timetable conflict."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession)
        .filter(ScheduledSession.version_id == version_id)
        .order_by(ScheduledSession.id)
        .all()
    )
    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    if solver_input.config.entire_p7_locked and locked_violation_msg is None:
        touches_p7 = (
            payload.start_period == 7
            or any(m.start_period == 7 for m in moving_rows)
        )
        if touches_p7:
            locked_violation_msg = "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before moving P7 sessions."

    target_ids: set[int] = {int(sid) for sid in payload.session_ids if sid}
    if not target_ids:
        base_unsched = compute_unscheduled_items(solver_input, solver_input.baseline_sessions)
        report = validate_schedule(solver_input, solver_input.baseline_sessions, base_unsched)
        for n in report.notifications:
            if n.severity != "RED":
                continue
            if payload.rule_code and n.rule_code != payload.rule_code:
                continue
            if payload.day_of_week is not None and n.day_of_week != payload.day_of_week:
                continue
            if payload.start_period is not None and n.start_period != payload.start_period:
                continue
            if payload.room_code and n.room_code != payload.room_code:
                continue
            target_ids.update(sid for sid in n.affected_session_ids if sid > 0)

    if not target_ids:
        raise HTTPException(status_code=400, detail="No conflicting sessions found to resolve.")

    ok, out_snaps, diffs, msg = solve_conflict_resolution(
        solver_input,
        solver_input.baseline_sessions,
        target_ids,
    )
    if not ok:
        fail_val = MoveValidationResult(
            status="RED",
            category="IMPOSSIBLE",
            allowed=False,
            requires_cascade=False,
            health="INVALID",
            summary_message=msg,
            hard_errors=[
                ValidationNotification(
                    id="RED_RESOLVE_IMPOSSIBLE",
                    severity="RED",
                    rule_code=payload.rule_code or "CONFLICT_RESOLUTION_FAILED",
                    title="Automatic conflict resolution blocked",
                    explanation=msg,
                    affected_session_ids=sorted(target_ids),
                )
            ],
            affected_session_ids=sorted(target_ids),
        )
        if payload.dry_run:
            return {
                "validation": fail_val.model_dump(),
                "moved_session_ids": sorted(target_ids),
                "coordinated_count": 0,
            }
        raise HTTPException(
            status_code=409,
            detail={
                "message": msg,
                "conflicts": [msg],
                "validation": fail_val.model_dump(),
            },
        )

    impact = evaluate_move_impact(
        solver_input,
        solver_input.baseline_sessions,
        out_snaps,
        summary_context=msg,
    )
    impact.category = "CASCADE_REQUIRED"
    impact.requires_cascade = True
    impact.cascade_diff = diffs
    impact.cascade_moved_count = len(diffs)
    impact.summary_message = msg

    if not impact.allowed:
        if payload.dry_run:
            return {
                "validation": impact.model_dump(),
                "moved_session_ids": [d.session_id for d in diffs if d.session_id is not None],
                "coordinated_count": len(diffs),
            }
        raise HTTPException(
            status_code=409,
            detail={
                "message": impact.summary_message,
                "conflicts": [e.explanation for e in impact.hard_errors],
                "validation": impact.model_dump(),
            },
        )

    moved_ids = [d.session_id for d in diffs if d.session_id is not None]
    if payload.dry_run:
        return {
            "validation": impact.model_dump(),
            "moved_session_ids": moved_ids,
            "coordinated_count": len(diffs),
        }

    before_snap = _serialize_version_sessions(all_sessions)
    row_by_id = {r.id: r for r in all_sessions}
    for snap in out_snaps:
        if snap.session_id and snap.session_id in row_by_id:
            rw = row_by_id[snap.session_id]
            rw.day_of_week = snap.day_of_week
            rw.start_period = snap.start_period
            rw.room_id = snap.room_id
            rw.faculty_id = snap.faculty_id
            rw.secondary_faculty_id = snap.secondary_faculty_id
            rw.display_faculty_code = snap.display_faculty_code

    db.flush()
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="RESOLVE_CONFLICT",
        summary=msg,
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    _refresh_version_counters(db, version)
    db.commit()
    return {
        "validation": impact.model_dump(),
        "moved_session_ids": moved_ids,
        "coordinated_count": len(diffs),
    }


def get_room_availability_for_slot(
    db: Session,
    version_id: int,
    day_of_week: int,
    period_no: int,
    *,
    duration_periods: int = 1,
    exclude_session_id: int | None = None,
) -> dict:
    """Return free, occupied, and restricted room status for a target day+period interval."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    fac_by_id = {f.id: f for f in solver_input.faculty}
    home_div_by_room = {d.home_classroom_id: d.name for d in solver_input.divisions if d.home_classroom_id is not None}
    blocked_set = set(solver_input.blocked_room_slots or [])
    target_periods = [period_no + off for off in range(max(1, duration_periods))]

    occ_by_room: dict[int, list] = {}
    for s in solver_input.baseline_sessions:
        if exclude_session_id is not None and s.session_id == exclude_session_id:
            continue
        # Ignore non-academic P7 placeholders
        if s.subject_id is None and s.faculty_id is None and s.session_type == "ACTIVITY":
            continue
        s_periods = set(range(s.start_period, s.start_period + s.duration_periods))
        if s.day_of_week == day_of_week and any(p in s_periods for p in target_periods):
            occ_by_room.setdefault(s.room_id, []).append(s)

    rooms_out = []
    for rm in solver_input.rooms:
        is_restricted = (not getattr(rm, "active", True)) or any((rm.id, day_of_week, p) in blocked_set for p in target_periods)
        occ_list = occ_by_room.get(rm.id, [])
        available = (not is_restricted) and (len(occ_list) == 0)
        status = "FREE" if available else ("RESTRICTED" if is_restricted and len(occ_list) == 0 else "OCCUPIED")
        allocs = []
        for s in occ_list:
            f_obj = fac_by_id.get(s.faculty_id) if s.faculty_id else None
            allocs.append(
                {
                    "session_id": s.session_id,
                    "division_name": s.division_name,
                    "subject_name": s.subject_name or s.custom_label or s.subject_short_name,
                    "subject_short_name": s.subject_short_name or s.custom_label or "SUBJ",
                    "faculty_code": s.display_faculty_code,
                    "faculty_name": f_obj.full_name if f_obj else ("" if s.display_faculty_code == "NONE" else s.display_faculty_code),
                    "session_type": s.session_type,
                    "practical_group_name": s.practical_group_name or "",
                    "is_locked": s.is_locked,
                }
            )
        rooms_out.append(
            {
                "room_id": rm.id,
                "room_code": rm.code,
                "room_name": getattr(rm, "name", "") or f"Room {rm.code}",
                "room_type": rm.room_type,
                "capacity": rm.capacity,
                "home_division_name": home_div_by_room.get(rm.id, ""),
                "available": available,
                "status": status,
                "is_locked": any(a["is_locked"] for a in allocs),
                "existing_allocations": allocs,
            }
        )

    return {
        "version_id": version_id,
        "day_of_week": day_of_week,
        "period_no": period_no,
        "duration_periods": duration_periods,
        "free_rooms": [r for r in rooms_out if r["available"]],
        "occupied_or_restricted_rooms": [r for r in rooms_out if not r["available"]],
        "rooms": rooms_out,
    }
