"""Manual Timetable Builder (Assisted Placement Mode), 1+1 Practical Builder & Version Lifecycle (V17 Parts 3, 4 & 8)."""
from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.engine.contracts import CascadeAlternative, SolverSessionSnapshot
from app.engine.validator import compute_unscheduled_items, evaluate_move_impact, validate_schedule
from app.models.academic import (
    Division,
    Faculty,
    PracticalGroup,
    Room,
    Subject,
    SubjectRoomPreference,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduleVersion, ScheduledSession
from app.models.system import AuditLog, SystemSetting
from app.schemas import PlacePaletteBlockRequest
from app.services.curriculum_service import calculate_capacity_impact
from app.services.editor_service import (
    _refresh_version_counters,
    _serialize_version_sessions,
    record_command_history,
)
from app.services.scheduler_bridge import build_solver_input_from_db

DAY_SHORT = ["MON", "TUE", "WED", "THU", "FRI"]


def _require_curriculum_verified(db: Session) -> None:
    row = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification").first()
    if not row or not row.value_json:
        raise HTTPException(
            status_code=412,
            detail="Academic load verification must be approved before creating a scratch timetable.",
        )
    data = json.loads(row.value_json)
    if data.get("status") != "APPROVED":
        raise HTTPException(
            status_code=412,
            detail="Academic load verification is still PENDING_REVIEW. Approve the verified academic load before building a new timetable.",
        )


def create_blank_version(
    db: Session,
    term_id: int,
    *,
    name: str = "Manual Timetable Draft",
    notes: str = "",
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    """Create a fresh empty timetable version after curriculum verification is approved."""
    _require_curriculum_verified(db)
    cap = calculate_capacity_impact(db, term_id)
    total_req = sum(d["lecture_hours"] + d["practical_batch_hours"] for d in cap["divisions"])

    max_v = db.query(ScheduleVersion.version_number).filter(ScheduleVersion.term_id == term_id).order_by(ScheduleVersion.version_number.desc()).first()
    next_no = (max_v[0] + 1) if max_v else 1

    ver = ScheduleVersion(
        term_id=term_id,
        version_number=next_no,
        name=name.strip() or f"Manual Draft v{next_no}",
        status="DRAFT",
        version_type="MANUAL",
        is_approved=False,
        solver_status="MANUAL_DRAFT",
        objective_score=0.0,
        solve_time_ms=0,
        total_required_hours=total_req,
        total_scheduled_hours=0,
        total_unscheduled_hours=total_req,
        hard_conflicts_count=0,
        validation_summary_json=json.dumps({"notes": notes, "mode": "MANUAL"}),
        created_by=actor_username,
        created_at=datetime.now(timezone.utc),
    )
    db.add(ver)
    db.flush()
    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="CREATE_BLANK_TIMETABLE",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"name": ver.name, "version_number": ver.version_number}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def duplicate_version(
    db: Session,
    source_version_id: int,
    *,
    name: str = "",
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    src = db.query(ScheduleVersion).filter(ScheduleVersion.id == source_version_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Source ScheduleVersion not found")
    max_v = db.query(ScheduleVersion.version_number).filter(ScheduleVersion.term_id == src.term_id).order_by(ScheduleVersion.version_number.desc()).first()
    next_no = (max_v[0] + 1) if max_v else 1

    copy_ver = ScheduleVersion(
        term_id=src.term_id,
        version_number=next_no,
        name=name.strip() or f"{src.name} (Copy v{next_no})",
        status="DRAFT",
        version_type="MANUAL" if src.version_type == "MANUAL" else src.version_type,
        is_approved=False,
        parent_version_id=src.id,
        solver_status=src.solver_status,
        objective_score=src.objective_score,
        solve_time_ms=0,
        total_required_hours=src.total_required_hours,
        total_scheduled_hours=src.total_scheduled_hours,
        total_unscheduled_hours=src.total_unscheduled_hours,
        hard_conflicts_count=src.hard_conflicts_count,
        validation_summary_json=src.validation_summary_json,
        created_by=actor_username,
        created_at=datetime.now(timezone.utc),
    )
    db.add(copy_ver)
    db.flush()

    src_sessions = db.query(ScheduledSession).filter(ScheduledSession.version_id == src.id).all()
    for s in src_sessions:
        db.add(
            ScheduledSession(
                version_id=copy_ver.id,
                requirement_id=s.requirement_id,
                faculty_id=s.faculty_id,
                secondary_faculty_id=s.secondary_faculty_id,
                display_faculty_code=s.display_faculty_code,
                subject_id=s.subject_id,
                division_id=s.division_id,
                practical_group_id=s.practical_group_id,
                room_id=s.room_id,
                day_of_week=s.day_of_week,
                start_period=s.start_period,
                duration_periods=s.duration_periods,
                session_type=s.session_type,
                is_locked=s.is_locked,
                is_provisional=s.is_provisional,
                attribution_status=s.attribution_status,
                sync_group_id=s.sync_group_id,
                split_group_id=s.split_group_id,
                split_part_index=s.split_part_index,
                custom_label=s.custom_label,
                notes=s.notes,
            )
        )

    db.add(
        AuditLog(
            term_id=src.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="DUPLICATE_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(copy_ver.id),
            details_json=json.dumps({"from_version_id": src.id, "name": copy_ver.name}),
        )
    )
    db.commit()
    db.refresh(copy_ver)
    return copy_ver


def rename_version(
    db: Session,
    version_id: int,
    new_name: str,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    clean_name = new_name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Version name cannot be empty")
    old_name = ver.name
    ver.name = clean_name
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="RENAME_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"old_name": old_name, "new_name": clean_name}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def approve_version(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    """Mark version as APPROVED without replacing active PUBLISHED timetable until explicitly published."""
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if ver.hard_conflicts_count > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot mark version '{ver.name}' as approved while {ver.hard_conflicts_count} hard conflict(s) remain.",
        )
    ver.is_approved = True
    if ver.status == "DRAFT":
        ver.status = "APPROVED"
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="APPROVE_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"name": ver.name}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def delete_working_version(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if ver.status == "PUBLISHED":
        raise HTTPException(status_code=409, detail="Cannot delete the active PUBLISHED timetable.")
    vname = ver.name
    tid = ver.term_id
    db.delete(ver)
    db.add(
        AuditLog(
            term_id=tid,
            actor_username=actor_username,
            actor_role=actor_role,
            action="DELETE_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(version_id),
            details_json=json.dumps({"name": vname}),
        )
    )
    db.commit()
    return {"deleted": version_id, "name": vname}


def save_draft_version(
    db: Session,
    version_id: int,
    *,
    name: str | None = None,
    notes: str | None = None,
    actor_username: str = "admin",
    actor_role: str = "ADMIN",
) -> ScheduleVersion:
    """Explicitly save/checkpoint a working version in DRAFT state and refresh validation counters."""
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if ver.status == "PUBLISHED":
        raise HTTPException(
            status_code=409,
            detail="Active PUBLISHED timetable cannot be converted back into DRAFT directly. Duplicate it into a working draft instead.",
        )
    if name is not None and name.strip():
        ver.name = name.strip()
    if ver.status in ("PIPELINE", "APPROVED", "EXPERIMENTAL", "ARCHIVED"):
        ver.status = "DRAFT"
        ver.is_approved = False
    if notes is not None:
        meta = {}
        try:
            meta = json.loads(ver.validation_summary_json or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except (ValueError, TypeError):
            meta = {}
        meta["notes"] = notes
        ver.validation_summary_json = json.dumps(meta)
    _refresh_version_counters(db, ver)
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="SAVE_DRAFT",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"name": ver.name, "status": ver.status}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def move_version_to_pipeline(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "admin",
    actor_role: str = "ADMIN",
) -> ScheduleVersion:
    """Promote a DRAFT/APPROVED working timetable to PIPELINE staging for validation & preview before publishing."""
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if ver.status == "PUBLISHED":
        raise HTTPException(status_code=409, detail="Version is already the active PUBLISHED timetable.")
    _refresh_version_counters(db, ver)
    ver.status = "PIPELINE"
    ver.is_approved = False
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="MOVE_TO_PIPELINE",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps(
                {"name": ver.name, "hard_conflicts_count": ver.hard_conflicts_count}
            ),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def resume_version_editing(
    db: Session,
    version_id: int,
    *,
    actor_username: str = "admin",
    actor_role: str = "ADMIN",
) -> ScheduleVersion:
    """Return a PIPELINE/APPROVED candidate back into editable DRAFT without touching the active PUBLISHED version."""
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if ver.status == "PUBLISHED":
        raise HTTPException(status_code=409, detail="Cannot revert an active PUBLISHED version to DRAFT directly; duplicate instead.")
    ver.status = "DRAFT"
    ver.is_approved = False
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="RESUME_DRAFT_EDITING",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"name": ver.name}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def publish_schedule_version(
    db: Session,
    version_id: int,
    *,
    confirm: bool = True,
    notes: str = "",
    actor_username: str = "admin",
    actor_role: str = "ADMIN",
) -> ScheduleVersion:
    """Safely publish a validated conflict-free timetable, archiving prior PUBLISHED versions for rollback."""
    if not confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirm=true) is required before publishing.")
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    solver_input = build_solver_input_from_db(db=db, term_id=ver.term_id, base_version_id=ver.id, locked_only=False)
    if not solver_input.baseline_sessions:
        raise HTTPException(
            status_code=409,
            detail={
                "message": f"Cannot publish empty timetable '{ver.name}' with 0 scheduled sessions.",
                "conflicts": ["No scheduled sessions exist in this draft."],
            },
        )
    report = validate_schedule(solver_input, solver_input.baseline_sessions)
    if report.hard_conflicts:
        raise HTTPException(
            status_code=409,
            detail={
                "message": f"Cannot publish '{ver.name}' while {len(report.hard_conflicts)} hard constraint violation(s) remain.",
                "conflicts": report.hard_conflicts[:12],
            },
        )
    _refresh_version_counters(db, ver)
    db.query(ScheduleVersion).filter(
        ScheduleVersion.term_id == ver.term_id,
        ScheduleVersion.status == "PUBLISHED",
        ScheduleVersion.id != ver.id,
    ).update({"status": "ARCHIVED"})
    ver.status = "PUBLISHED"
    ver.is_approved = True
    db.add(
        AuditLog(
            term_id=ver.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="PUBLISH_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(ver.id),
            details_json=json.dumps({"version_number": ver.version_number, "name": ver.name, "notes": notes}),
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def _pick_free_lab_for_batch(
    labs: list[Room],
    pref_room_ids: list[int],
    busy_room_slots: set[tuple[int, int, int]],
    day: int,
    periods: list[int],
) -> Room | None:
    ordered_ids = list(dict.fromkeys(pref_room_ids + [r.id for r in labs]))
    labs_by_id = {r.id: r for r in labs}
    for rid in ordered_ids:
        rm = labs_by_id.get(rid)
        if not rm:
            continue
        if not any((rid, day, p) in busy_room_slots for p in periods):
            return rm
    return None


def _pick_free_room_from_pool(
    pool: list[Room],
    busy_room_slots: set[tuple[int, int, int]],
    day: int,
    periods: list[int],
) -> Room | None:
    for rm in pool:
        if not any((rm.id, day, p) in busy_room_slots for p in periods):
            return rm
    return None


def _suggest_alternative_slots(
    solver_input,
    baseline_snaps: list[SolverSessionSnapshot],
    sample_snaps: list[SolverSessionSnapshot],
    duration: int,
    labs: list[Room],
    fallback_rooms: list[Room],
    pref_room_ids: list[int],
    busy_room_slots: set[tuple[int, int, int]],
    div_home_room_id: int | None,
) -> list[CascadeAlternative]:
    alts: list[CascadeAlternative] = []
    starts = [1, 3, 5] if duration == 2 else [1, 2, 3, 4, 5, 6]
    for d in range(5):
        for p in starts:
            test_snaps = [s.model_copy() for s in baseline_snaps]
            temp_busy = set(busy_room_slots)
            periods = [p + off for off in range(duration)]
            ok_rooms = True
            placed_trials: list[SolverSessionSnapshot] = []
            for s in sample_snaps:
                tr = s.model_copy(update={"day_of_week": d, "start_period": p})
                if tr.session_type == "PRACTICAL":
                    rm = _pick_free_lab_for_batch(labs, pref_room_ids, temp_busy, d, periods)
                    if not rm and not solver_input.config.enforce_lab_only_practical:
                        rm = _pick_free_room_from_pool(fallback_rooms, temp_busy, d, periods)
                    if not rm:
                        ok_rooms = False
                        break
                    tr.room_id = rm.id
                    tr.room_code = rm.code
                    for pp in periods:
                        temp_busy.add((rm.id, d, pp))
                elif div_home_room_id:
                    tr.room_id = div_home_room_id
                placed_trials.append(tr)
            if not ok_rooms:
                continue
            val = evaluate_move_impact(solver_input, baseline_snaps, test_snaps + placed_trials)
            if val.allowed:
                alts.append(
                    CascadeAlternative(
                        day_of_week=d,
                        day_name=DAY_SHORT[d],
                        start_period=p,
                        mode="DIRECT",
                        moved_count=0,
                        summary=f"Direct valid slot: {DAY_SHORT[d]} P{p}" + (f"-P{p+1}" if duration == 2 else ""),
                    )
                )
                if len(alts) >= 4:
                    return alts
    return alts


def place_palette_block(
    db: Session,
    version_id: int,
    payload: PlacePaletteBlockRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Validate & place a block from the Subject Palette into a manual/draft timetable."""
    ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession)
        .filter(ScheduledSession.version_id == version_id)
        .order_by(ScheduledSession.id)
        .all()
    )
    div = db.query(Division).filter(Division.id == payload.division_id, Division.term_id == ver.term_id).first()
    if not div:
        raise HTTPException(status_code=404, detail="Division not found")

    rooms = db.query(Room).filter(Room.active.is_(True)).order_by(Room.code).all()
    rooms_by_id = {r.id: r for r in rooms}
    labs = [r for r in rooms if r.room_type == "LAB"]
    classrooms = [r for r in rooms if r.room_type == "CLASSROOM"]
    other_rooms = [r for r in rooms if r.room_type not in ("CLASSROOM", "LAB")]
    fac_by_id = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == ver.term_id).all()}
    groups_by_id = {g.id: g for g in db.query(PracticalGroup).filter(PracticalGroup.term_id == ver.term_id, PracticalGroup.active.is_(True)).all()}

    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first() if payload.subject_id else None
    req = db.query(TeachingRequirement).filter(TeachingRequirement.id == payload.requirement_id).first() if payload.requirement_id else None

    solver_input = build_solver_input_from_db(db=db, term_id=ver.term_id, base_version_id=version_id, locked_only=False)
    solver_input.config.allow_partial_draft = True
    allow_p7_eff = bool(payload.allow_p7 or payload.target_period == 7)
    if allow_p7_eff or payload.session_type == "ACTIVITY":
        solver_input.config.enforce_p7_outside_syllabus = False

    entire_p7_lock_msg: str | None = None
    if payload.target_period == 7 and solver_input.config.entire_p7_locked:
        entire_p7_lock_msg = "Entire P7 period is LOCKED (Option A). Unlock Entire P7 before adding blocks to P7."

    # Build busy room lookup (existing allocations + configured unavailable room slots)
    busy_rooms: set[tuple[int, int, int]] = set(solver_input.blocked_room_slots or [])
    for es in all_sessions:
        for pp in range(es.start_period, es.start_period + es.duration_periods):
            busy_rooms.add((es.room_id, es.day_of_week, pp))

    pref_room_ids: list[int] = []
    if subj:
        prefs = (
            db.query(SubjectRoomPreference)
            .filter(SubjectRoomPreference.subject_id == subj.id)
            .order_by(SubjectRoomPreference.priority_rank)
            .all()
        )
        pref_room_ids = [p.room_id for p in prefs]

    # Determine duration & coordinated targets
    dur = payload.duration_periods or (1 if payload.split_mode in ("SPLIT_PART1", "SPLIT_PART2") or payload.session_type != "PRACTICAL" else 2)
    if payload.session_type == "PRACTICAL" and dur == 2 and payload.target_period not in (1, 3, 5) and payload.split_mode == "FULL":
        # Allow returning clean RED feedback rather than raising 400 in dry_run!
        pass

    candidate_new: list[SolverSessionSnapshot] = []
    over_allocation = False
    over_alloc_msg = ""

    if payload.session_type == "PRACTICAL":
        is_indep_subj = bool(subj and (getattr(subj, "batch_scheduling_mode", "COORDINATED") or "COORDINATED").upper() == "INDEPENDENT")
        eff_coord = bool(payload.place_coordinated and not is_indep_subj and not payload.practical_group_id)
        # Find sibling requirements when coordinated, or exact requirement for independent batch
        if req:
            sib_reqs = (
                db.query(TeachingRequirement)
                .filter(
                    TeachingRequirement.term_id == ver.term_id,
                    TeachingRequirement.division_id == div.id,
                    TeachingRequirement.subject_id == req.subject_id,
                    TeachingRequirement.session_type == "PRACTICAL",
                    TeachingRequirement.active.is_(True),
                )
                .order_by(TeachingRequirement.id)
                .all()
            )
        else:
            sib_reqs = []

        temp_busy = set(busy_rooms)
        periods_to_cover = [payload.target_period + off for off in range(dur)]

        existing_pair_hours: dict[tuple[int | None, int | None], int] = {}
        for s in all_sessions:
            if s.division_id == div.id and s.session_type == "PRACTICAL":
                key = (s.requirement_id, s.practical_group_id)
                existing_pair_hours[key] = existing_pair_hours.get(key, 0) + s.duration_periods

        batches_to_place: list[tuple[TeachingRequirement | None, int | None]] = []
        if payload.practical_group_id:
            match_req = next(
                (sr for sr in sib_reqs if payload.practical_group_id in json.loads(sr.target_group_ids_json or "[]")),
                req,
            )
            batches_to_place.append((match_req, payload.practical_group_id))
        else:
            raw_candidates: list[tuple[TeachingRequirement | None, int | None]] = []
            search_reqs = sib_reqs if eff_coord else ([req] if req else [])
            for sr in search_reqs:
                gids = json.loads(sr.target_group_ids_json or "[]")
                if gids:
                    for gid in gids:
                        raw_candidates.append((sr, gid))
                else:
                    raw_candidates.append((sr, None))

            if not eff_coord and raw_candidates:
                picked = next(
                    ((sr, gid) for (sr, gid) in raw_candidates if existing_pair_hours.get((sr.id if sr else None, gid), 0) < (sr.weekly_hours if sr else 2)),
                    raw_candidates[0],
                )
                batches_to_place.append(picked)
            else:
                # If multiple batches share the same single non-null faculty_id, pick one unscheduled batch per faculty
                by_fac_candidates: dict[int | None, list[tuple[TeachingRequirement | None, int | None]]] = {}
                fac_order: list[int | None] = []
                for sr, gid in raw_candidates:
                    f_id = payload.faculty_id if payload.faculty_id else (sr.faculty_id if sr else None)
                    if f_id not in by_fac_candidates:
                        by_fac_candidates[f_id] = []
                        fac_order.append(f_id)
                    by_fac_candidates[f_id].append((sr, gid))

                for f_id in fac_order:
                    cands = by_fac_candidates[f_id]
                    if f_id is None or len(cands) == 1:
                        batches_to_place.extend(cands)
                    else:
                        picked = next(
                            ((sr, gid) for (sr, gid) in cands if existing_pair_hours.get((sr.id if sr else None, gid), 0) < (sr.weekly_hours if sr else 2)),
                            cands[0],
                        )
                        batches_to_place.append(picked)

        if not batches_to_place:
            div_fixed = [g.id for g in groups_by_id.values() if g.division_id == div.id and g.group_type == "FIXED_BATCH"]
            for gid in (div_fixed[:1] or [None]):
                batches_to_place.append((req, gid))

        # Re-evaluate over_allocation accurately using actual batches_to_place count
        over_allocation = False
        over_alloc_msg = ""
        if req:
            check_reqs = sib_reqs if eff_coord else ([batches_to_place[0][0]] if batches_to_place[0][0] else [req])
            req_ids_set = {sr.id for sr in check_reqs if sr}
            existing_batch_hrs = sum(
                s.duration_periods
                for s in all_sessions
                if s.requirement_id in req_ids_set
                and (eff_coord or not payload.practical_group_id or s.practical_group_id == payload.practical_group_id)
            )
            if eff_coord:
                expected_batch_hrs = sum(sr.weekly_hours * max(1, len(json.loads(sr.target_group_ids_json or "[]"))) for sr in check_reqs if sr)
            elif payload.practical_group_id:
                expected_batch_hrs = check_reqs[0].weekly_hours
            else:
                expected_batch_hrs = sum(sr.weekly_hours * max(1, len(json.loads(sr.target_group_ids_json or "[]"))) for sr in check_reqs if sr)
            placing_batches = max(1, len(batches_to_place))
            if existing_batch_hrs + dur * placing_batches > expected_batch_hrs:
                over_allocation = True
                over_alloc_msg = f"Over-allocation warning: {subj.short_name if subj else 'Practical'} would reach {existing_batch_hrs + dur * placing_batches}h > {expected_batch_hrs}h required."

        sync_uid = f"sync_{uuid.uuid4().hex[:10]}"
        existing_split_pairs = [
            s for s in all_sessions
            if s.division_id == div.id
            and s.subject_id == (subj.id if subj else payload.subject_id)
            and s.session_type == "PRACTICAL"
            and s.split_group_id is not None
            and s.split_part_index == 1
        ]
        has_p2_groups = {s.split_group_id for s in all_sessions if s.split_group_id and s.split_part_index == 2}
        pending_p1_by_grp_id: dict[int | None, ScheduledSession] = {
            s.practical_group_id: s
            for s in existing_split_pairs
            if s.split_group_id not in has_p2_groups
        }
        if payload.split_mode == "SPLIT_PART2" and existing_split_pairs:
            sample_p1 = next((s for s in pending_p1_by_grp_id.values()), None)
            if sample_p1 and sample_p1.sync_group_id:
                sync_uid = sample_p1.sync_group_id

        sync_group_eff = sync_uid if (eff_coord and len(batches_to_place) > 1) else None

        for sr, gid in batches_to_place:
            eff_req = sr or req
            req_none = bool(payload.display_faculty_code and payload.display_faculty_code.strip().upper() == "NONE" and payload.faculty_id is None)
            if req_none and len(batches_to_place) == 1:
                fac_id = None
                sec_fac_id = None
                fac_code = "NONE"
            else:
                fac_id = payload.faculty_id if (payload.faculty_id and len(batches_to_place) == 1) else (eff_req.faculty_id if eff_req else None)
                sec_fac_id = None if (payload.faculty_id and len(batches_to_place) == 1) else (eff_req.secondary_faculty_id if eff_req else None)
                fac_code = (
                    fac_by_id[fac_id].code
                    if (fac_id and fac_id in fac_by_id)
                    else (eff_req.display_faculty_code if eff_req and eff_req.display_faculty_code else "NONE")
                )
            chosen_room = None
            if payload.room_id and (len(batches_to_place) == 1 or not any((payload.room_id, payload.target_day, pp) in temp_busy for pp in periods_to_cover)):
                chosen_room = rooms_by_id.get(payload.room_id)
            if chosen_room is None:
                chosen_room = _pick_free_lab_for_batch(labs, pref_room_ids, temp_busy, payload.target_day, periods_to_cover)
            if chosen_room is None and not solver_input.config.enforce_lab_only_practical:
                chosen_room = _pick_free_room_from_pool(classrooms + other_rooms, temp_busy, payload.target_day, periods_to_cover)
            if chosen_room is None and labs:
                chosen_room = labs[0]
            elif chosen_room is None and classrooms:
                chosen_room = classrooms[0]
            if chosen_room is None:
                raise HTTPException(status_code=400, detail="No active room configured")
            for pp in periods_to_cover:
                temp_busy.add((chosen_room.id, payload.target_day, pp))

            sg_id = None
            sp_idx = None
            if payload.split_mode == "SPLIT_PART1":
                sg_id = payload.split_group_id or f"split_{uuid.uuid4().hex[:10]}"
                sp_idx = 1
            elif payload.split_mode == "SPLIT_PART2":
                match_p1 = pending_p1_by_grp_id.get(gid)
                sg_id = (match_p1.split_group_id if match_p1 else None) or payload.split_group_id or f"split_{uuid.uuid4().hex[:10]}"
                sp_idx = 2

            grp_obj = groups_by_id.get(gid) if gid else None
            candidate_new.append(
                SolverSessionSnapshot(
                    session_id=None,
                    requirement_id=eff_req.id if eff_req else None,
                    faculty_id=fac_id,
                    secondary_faculty_id=sec_fac_id,
                    display_faculty_code=fac_code,
                    attribution_status=eff_req.attribution_status if eff_req else "CONFIRMED",
                    subject_id=subj.id if subj else None,
                    subject_name=subj.name if subj else (payload.custom_label or "Practical"),
                    subject_short_name=subj.short_name if subj else (payload.custom_label or "PR"),
                    division_id=div.id,
                    division_name=div.name,
                    practical_group_id=gid,
                    practical_group_name=grp_obj.name if grp_obj else None,
                    room_id=chosen_room.id,
                    room_code=chosen_room.code,
                    day_of_week=payload.target_day,
                    start_period=payload.target_period,
                    duration_periods=dur,
                    session_type="PRACTICAL",
                    is_locked=payload.is_locked,
                    sync_group_id=sync_group_eff,
                    split_group_id=sg_id,
                    split_part_index=sp_idx,
                    custom_label=payload.custom_label,
                    allow_p7_slot=allow_p7_eff,
                    notes="[P7_AUTHORIZED] Placed via Manual Timetable Builder" if payload.target_period == 7 else "Placed via Manual Timetable Builder",
                )
            )
    else:
        # Whole-class Lecture / Tutorial / Training / Activity
        if req:
            existing_hrs = sum(s.duration_periods for s in all_sessions if s.requirement_id == req.id)
            if existing_hrs + dur > req.weekly_hours:
                over_allocation = True
                over_alloc_msg = f"Over-allocation warning: {subj.short_name if subj else payload.custom_label} will reach {existing_hrs + dur}h > {req.weekly_hours}h required."

        if payload.room_id:
            rm = rooms_by_id.get(payload.room_id)
        else:
            home_rm = rooms_by_id.get(div.home_classroom_id) if div.home_classroom_id else None
            periods_whole = [payload.target_period + off for off in range(dur)]
            if home_rm and not any((home_rm.id, payload.target_day, pp) in busy_rooms for pp in periods_whole):
                rm = home_rm
            else:
                rm = (
                    _pick_free_room_from_pool(classrooms + other_rooms, busy_rooms, payload.target_day, periods_whole)
                    or home_rm
                    or (classrooms[0] if classrooms else (rooms[0] if rooms else None))
                )
        if not rm:
            raise HTTPException(status_code=400, detail="No classroom available for placement")

        req_none = bool(payload.display_faculty_code and payload.display_faculty_code.strip().upper() == "NONE" and payload.faculty_id is None)
        if req_none:
            fac_id = None
            sec_fac_id = None
            fac_code = "NONE"
        else:
            fac_id = payload.faculty_id if payload.faculty_id is not None else (req.faculty_id if req else None)
            sec_fac_id = None if payload.faculty_id is not None else (req.secondary_faculty_id if req else None)
            fac_code = (
                fac_by_id[fac_id].code
                if (fac_id and fac_id in fac_by_id)
                else (req.display_faculty_code if req and req.display_faculty_code else "NONE")
            )
        candidate_new.append(
            SolverSessionSnapshot(
                session_id=None,
                requirement_id=req.id if req else None,
                faculty_id=fac_id,
                secondary_faculty_id=sec_fac_id,
                display_faculty_code=fac_code,
                attribution_status=req.attribution_status if req else "CONFIRMED",
                subject_id=subj.id if subj else None,
                subject_name=subj.name if subj else (payload.custom_label or payload.session_type),
                subject_short_name=subj.short_name if subj else (payload.custom_label or payload.session_type),
                division_id=div.id,
                division_name=div.name,
                room_id=rm.id,
                room_code=rm.code,
                day_of_week=payload.target_day,
                start_period=payload.target_period,
                duration_periods=dur,
                session_type=payload.session_type,
                is_locked=payload.is_locked,
                custom_label=payload.custom_label,
                allow_p7_slot=allow_p7_eff,
                notes="[P7_AUTHORIZED] Placed via Manual Timetable Builder" if payload.target_period == 7 else "Placed via Manual Timetable Builder",
            )
        )

    # When over-allocation applies cleanly to an empty valid slot, let the explicit over-allocation confirmation guard prompt rather than blocking hard RED
    if over_allocation:
        solver_input.config.enforce_excess_hours_as_hard = False

    combined = [s.model_copy() for s in solver_input.baseline_sessions] + candidate_new
    lbl = candidate_new[0].subject_short_name if candidate_new else "Block"
    validation = evaluate_move_impact(
        solver_input,
        solver_input.baseline_sessions,
        combined,
        locked_violation_msg=entire_p7_lock_msg,
        summary_context=f"{div.name} {lbl} -> {DAY_SHORT[payload.target_day]} P{payload.target_period}",
    )

    if over_allocation and not payload.confirm_over_allocation and validation.allowed:
        validation.status = "YELLOW"
        validation.summary_message = over_alloc_msg

    if not validation.allowed:
        validation.alternatives = _suggest_alternative_slots(
            solver_input,
            solver_input.baseline_sessions,
            candidate_new,
            dur,
            labs,
            classrooms + other_rooms,
            pref_room_ids,
            busy_rooms,
            div.home_classroom_id,
        )

    if payload.dry_run:
        return {
            "validation": validation.model_dump(),
            "placed_session_ids": [],
            "coordinated_count": len(candidate_new),
            "over_allocation": over_allocation,
            "over_allocation_message": over_alloc_msg,
        }

    if not validation.allowed:
        raise HTTPException(
            status_code=409,
            detail={
                "message": validation.summary_message,
                "conflicts": [e.explanation for e in validation.hard_errors],
                "validation": validation.model_dump(),
            },
        )

    if over_allocation and not payload.confirm_over_allocation:
        raise HTTPException(
            status_code=409,
            detail={
                "message": over_alloc_msg + " Set confirm_over_allocation=true to allow extra hours.",
                "over_allocation": True,
                "validation": validation.model_dump(),
            },
        )

    before_snap = _serialize_version_sessions(all_sessions)
    new_rows: list[ScheduledSession] = []
    for snap in candidate_new:
        rw = ScheduledSession(
            version_id=ver.id,
            requirement_id=snap.requirement_id,
            faculty_id=snap.faculty_id,
            secondary_faculty_id=snap.secondary_faculty_id,
            display_faculty_code=snap.display_faculty_code,
            subject_id=snap.subject_id,
            division_id=snap.division_id,
            practical_group_id=snap.practical_group_id,
            room_id=snap.room_id,
            day_of_week=snap.day_of_week,
            start_period=snap.start_period,
            duration_periods=snap.duration_periods,
            session_type=snap.session_type,
            is_locked=snap.is_locked,
            is_provisional=snap.is_provisional,
            attribution_status=snap.attribution_status,
            sync_group_id=snap.sync_group_id,
            split_group_id=snap.split_group_id,
            split_part_index=snap.split_part_index,
            custom_label=snap.custom_label,
            notes=snap.notes or "Placed via Manual Timetable Builder",
        )
        db.add(rw)
        new_rows.append(rw)

    db.flush()
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == ver.id).order_by(ScheduledSession.id).all()
    )
    record_command_history(
        db,
        term_id=ver.term_id,
        version_id=ver.id,
        action_type="PLACE_BLOCK",
        summary=f"Placed {div.name} {lbl} on {DAY_SHORT[payload.target_day]} P{payload.target_period} ({len(new_rows)} block(s))",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    _refresh_version_counters(db, ver)
    ver.total_scheduled_hours = sum(s.duration_periods for s in combined if s.start_period <= 6)
    unsched_after = compute_unscheduled_items(solver_input, combined)
    ver.total_unscheduled_hours = sum(u.remaining_hours for u in unsched_after)
    db.commit()

    return {
        "validation": validation.model_dump(),
        "placed_session_ids": [r.id for r in new_rows],
        "coordinated_count": len(new_rows),
        "over_allocation": over_allocation,
        "over_allocation_message": over_alloc_msg,
    }
