"""Centralized schedule configuration, flexible P7 timing, dual P7 locking, and P7 replacement service."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.engine.validator import evaluate_move_impact, validate_schedule
from app.models.academic import (
    AcademicTerm,
    Division,
    Faculty,
    PracticalGroup,
    Room,
    SpecialActivity,
    Subject,
    TimeSlot,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduledSession, ScheduleVersion
from app.models.system import AuditLog, SystemSetting
from app.schemas import (
    P7BlockLockRequest,
    P7BlockReplaceRequest,
    P7ConfigUpdateRequest,
    P7EntireLockRequest,
)
from app.services.editor_service import (
    _refresh_version_counters,
    _serialize_version_sessions,
    record_command_history,
)
from app.services.scheduler_bridge import build_solver_input_from_db


def _hhmm_to_mins(hhmm: str) -> int:
    try:
        h, m = map(int, hhmm.strip().split(":"))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError("Out of range")
        return h * 60 + m
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid HH:MM time format: '{hhmm}'") from exc


def _mins_to_hhmm(mins: int) -> str:
    if mins < 0 or mins > 23 * 60 + 59:
        raise HTTPException(status_code=400, detail="Calculated P7 time exceeds valid 24-hour day bounds")
    return f"{mins // 60:02d}:{mins % 60:02d}"


def format_12h(hhmm: str) -> str:
    """Format 24-hour '13:30' cleanly as '1:30 PM'."""
    h, m = map(int, hhmm.strip().split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"


def _active_term(db: Session, term_id: int | None = None) -> AcademicTerm:
    if term_id is not None:
        t = db.query(AcademicTerm).filter(AcademicTerm.id == term_id).first()
        if t:
            return t
    t = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if not t:
        t = db.query(AcademicTerm).first()
    if not t:
        raise HTTPException(status_code=404, detail="Active academic term not found")
    return t


def ensure_schedule_config(db: Session, term_id: int | None = None) -> dict:
    """Build or synchronize centralized period, break-band, and P7 timing config from DB + settings."""
    term = _active_term(db, term_id)
    mon_slots = (
        db.query(TimeSlot)
        .filter(TimeSlot.term_id == term.id, TimeSlot.day_of_week == 0)
        .order_by(TimeSlot.period_no)
        .all()
    )
    slot_by_p = {s.period_no: s for s in mon_slots}

    setting = db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first()
    saved: dict = {}
    if setting and setting.value_json:
        try:
            saved = json.loads(setting.value_json)
        except (ValueError, TypeError):
            saved = {}

    saved_p7 = saved.get("p7_config", {}) if isinstance(saved, dict) else {}
    entire_p7_locked = bool(saved_p7.get("entire_p7_locked", False))

    periods = []
    for p in range(1, 8):
        ts = slot_by_p.get(p)
        st = ts.start_time if ts else (saved_p7.get("start_time", "15:45") if p == 7 else f"{8 + p:02d}:45")
        et = ts.end_time if ts else (saved_p7.get("end_time", "16:30") if p == 7 else f"{9 + p:02d}:45")
        dur = ts.duration_minutes if ts else (saved_p7.get("duration_minutes", 45) if p == 7 else 60)
        cat = ts.slot_category if ts else ("P7_SPECIAL" if p == 7 else "REGULAR")
        periods.append(
            {
                "period_no": p,
                "label": f"P{p}",
                "start_time": st,
                "end_time": et,
                "duration_minutes": dur,
                "slot_category": cat,
                "time_range_24h": f"{st}–{et}",
                "time_range_12h": f"{format_12h(st)} – {format_12h(et)}",
            }
        )

    p2, p3 = slot_by_p.get(2), slot_by_p.get(3)
    p4, p5 = slot_by_p.get(4), slot_by_p.get(5)
    long_st = p2.end_time if p2 else "10:45"
    long_et = p3.start_time if p3 else "11:30"
    short_st = p4.end_time if p4 else "13:30"
    short_et = p5.start_time if p5 else "13:45"
    long_dur = max(5, _hhmm_to_mins(long_et) - _hhmm_to_mins(long_st))
    short_dur = max(5, _hhmm_to_mins(short_et) - _hhmm_to_mins(short_st))

    breaks = [
        {
            "id": "long_break",
            "label": "LONG BREAK",
            "after_period": 2,
            "start_time": long_st,
            "end_time": long_et,
            "duration_minutes": long_dur,
            "time_range_24h": f"{long_st}–{long_et}",
            "time_range_12h": f"{format_12h(long_st)} – {format_12h(long_et)}",
            "color": "#FFF9C4",
        },
        {
            "id": "short_break",
            "label": "SHORT BREAK",
            "after_period": 4,
            "start_time": short_st,
            "end_time": short_et,
            "duration_minutes": short_dur,
            "time_range_24h": f"{short_st}–{short_et}",
            "time_range_12h": f"{format_12h(short_st)} – {format_12h(short_et)}",
            "color": "#FFF9C4",
        },
    ]

    p7_row = periods[6]
    p7_dur = p7_row["duration_minutes"]
    p7_mode = saved_p7.get("mode") or ("30m" if p7_dur == 30 else ("45m" if p7_dur == 45 else "CUSTOM"))
    if p7_dur == 30 and p7_mode != "CUSTOM":
        p7_mode = "30m"
    elif p7_dur == 45 and p7_mode != "CUSTOM":
        p7_mode = "45m"
    elif p7_dur not in (30, 45):
        p7_mode = "CUSTOM"

    cfg = {
        "term_id": term.id,
        "periods": periods,
        "breaks": breaks,
        "p7_config": {
            "mode": p7_mode,
            "duration_minutes": p7_dur,
            "start_time": p7_row["start_time"],
            "end_time": p7_row["end_time"],
            "time_range_24h": p7_row["time_range_24h"],
            "time_range_12h": p7_row["time_range_12h"],
            "entire_p7_locked": entire_p7_locked,
        },
    }

    if not setting:
        setting = SystemSetting(
            key="timetable_schedule_config",
            value_json=json.dumps(cfg),
            description="Centralized period, break band, and flexible P7 timing/lock configuration.",
        )
        db.add(setting)
        db.flush()
    else:
        setting.value_json = json.dumps(cfg)
    return cfg


def is_entire_p7_locked(db: Session, term_id: int | None = None) -> bool:
    return bool(ensure_schedule_config(db, term_id)["p7_config"].get("entire_p7_locked", False))


def _resolve_target_version(db: Session, term_id: int, version_id: int | None) -> ScheduleVersion | None:
    if version_id is not None:
        return db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    v = (
        db.query(ScheduleVersion)
        .filter(ScheduleVersion.term_id == term_id, ScheduleVersion.status == "PUBLISHED")
        .order_by(ScheduleVersion.id.desc())
        .first()
    )
    if v:
        return v
    return (
        db.query(ScheduleVersion)
        .filter(ScheduleVersion.term_id == term_id, ScheduleVersion.status != "ARCHIVED")
        .order_by(ScheduleVersion.id.desc())
        .first()
    )


def update_p7_config(
    db: Session,
    payload: P7ConfigUpdateRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Update centralized P7 mode (30m / 45m / CUSTOM), timing, overlap handling, and TimeSlots."""
    term = _active_term(db)
    cfg = ensure_schedule_config(db, term.id)
    if cfg["p7_config"].get("entire_p7_locked", False):
        msg = "Entire P7 period is LOCKED. Unlock Entire P7 before modifying P7 duration or timing."
        if payload.dry_run:
            return {"allowed": False, "conflicts": [msg], "auto_rescheduled": [], "schedule_config": cfg}
        raise HTTPException(status_code=409, detail=msg)

    mode = (payload.mode or "45m").upper()
    if mode not in ("30M", "45M", "CUSTOM"):
        raise HTTPException(status_code=400, detail="P7 mode must be '30m', '45m', or 'CUSTOM'")

    start_mins = _hhmm_to_mins(payload.start_time)
    if mode == "30M":
        dur = 30
        norm_mode = "30m"
    elif mode == "45M":
        dur = 45
        norm_mode = "45m"
    else:
        norm_mode = "CUSTOM"
        if payload.end_time and not payload.duration_minutes:
            dur = _hhmm_to_mins(payload.end_time) - start_mins
        elif payload.end_time and payload.duration_minutes:
            dur_from_end = _hhmm_to_mins(payload.end_time) - start_mins
            dur = payload.duration_minutes if payload.duration_minutes != 45 or dur_from_end <= 0 else dur_from_end
        else:
            dur = int(payload.duration_minutes or 45)
        if dur < 10 or dur > 120:
            raise HTTPException(status_code=400, detail="Custom P7 duration must be between 10 and 120 minutes")

    end_mins = start_mins + dur
    end_str = _mins_to_hhmm(end_mins)
    start_str = _mins_to_hhmm(start_mins)

    p6_slot = (
        db.query(TimeSlot)
        .filter(TimeSlot.term_id == term.id, TimeSlot.day_of_week == 0, TimeSlot.period_no == 6)
        .first()
    )
    p6_end_mins = _hhmm_to_mins(p6_slot.end_time) if p6_slot else _hhmm_to_mins("15:45")
    overlaps_p6 = start_mins < p6_end_mins

    target_version = _resolve_target_version(db, term.id, payload.version_id)
    conflicts: list[str] = []
    auto_rescheduled: list[dict] = []

    if overlaps_p6 and target_version is not None:
        all_sessions = (
            db.query(ScheduledSession)
            .filter(ScheduledSession.version_id == target_version.id)
            .order_by(ScheduledSession.id)
            .all()
        )
        p6_overlapping = [s for s in all_sessions if 6 in [s.start_period + o for o in range(s.duration_periods)]]
        locked_conflicts = [s for s in p6_overlapping if s.is_locked]
        if locked_conflicts:
            for lc in locked_conflicts:
                conflicts.append(
                    f"Locked P6 block #{lc.id} ({lc.display_faculty_code}) overlaps new P7 start time {start_str} (P6 ends {p6_slot.end_time if p6_slot else '15:45'})."
                )
        else:
            unlocked_p6 = [s for s in p6_overlapping if not s.is_locked]
            if unlocked_p6 and not payload.auto_resolve_unlocked:
                conflicts.append(
                    f"New P7 timing ({start_str}–{end_str}) overlaps {len(unlocked_p6)} P6 session(s)."
                )
            elif unlocked_p6 and payload.auto_resolve_unlocked:
                solver_input = build_solver_input_from_db(
                    db=db, term_id=term.id, base_version_id=target_version.id, locked_only=False
                )
                snaps = list(solver_input.baseline_sessions)
                rooms_by_type = {r.id: r.room_type for r in solver_input.rooms}
                for us in unlocked_p6:
                    moved_ok = False
                    cand_periods = [1, 3] if us.duration_periods == 2 else [1, 2, 3, 4, 5]
                    for cd in range(5):
                        for cp in cand_periods:
                            trial = []
                            for sp in snaps:
                                cp_sp = sp.model_copy()
                                if cp_sp.session_id == us.id:
                                    cp_sp.day_of_week = cd
                                    cp_sp.start_period = cp
                                trial.append(cp_sp)
                            res = evaluate_move_impact(solver_input, snaps, trial)
                            if res.allowed:
                                auto_rescheduled.append(
                                    {
                                        "session_id": us.id,
                                        "from": f"D{us.day_of_week} P{us.start_period}",
                                        "to": f"D{cd} P{cp}",
                                        "room_type": rooms_by_type.get(us.room_id, ""),
                                    }
                                )
                                snaps = trial
                                if not payload.dry_run:
                                    us.day_of_week = cd
                                    us.start_period = cp
                                moved_ok = True
                                break
                        if moved_ok:
                            break
                    if not moved_ok:
                        conflicts.append(
                            f"Unable to automatically reschedule unlocked P6 block #{us.id} ({us.display_faculty_code}) away from P7 overlap."
                        )

    if conflicts:
        if payload.dry_run:
            return {
                "allowed": False,
                "conflicts": conflicts,
                "auto_rescheduled": auto_rescheduled,
                "schedule_config": cfg,
            }
        raise HTTPException(
            status_code=409,
            detail={"message": conflicts[0], "conflicts": conflicts},
        )

    if payload.dry_run:
        preview_cfg = json.loads(json.dumps(cfg))
        preview_cfg["p7_config"].update(
            {
                "mode": norm_mode,
                "duration_minutes": dur,
                "start_time": start_str,
                "end_time": end_str,
                "time_range_24h": f"{start_str}–{end_str}",
                "time_range_12h": f"{format_12h(start_str)} – {format_12h(end_str)}",
            }
        )
        preview_cfg["periods"][6].update(
            {
                "duration_minutes": dur,
                "start_time": start_str,
                "end_time": end_str,
                "time_range_24h": f"{start_str}–{end_str}",
                "time_range_12h": f"{format_12h(start_str)} – {format_12h(end_str)}",
            }
        )
        return {
            "allowed": True,
            "conflicts": [],
            "auto_rescheduled": auto_rescheduled,
            "schedule_config": preview_cfg,
        }

    # Apply to all TimeSlot rows for P7
    p7_slots = (
        db.query(TimeSlot)
        .filter(TimeSlot.term_id == term.id, TimeSlot.period_no == 7)
        .all()
    )
    for ts in p7_slots:
        ts.start_time = start_str
        ts.end_time = end_str
        ts.duration_minutes = dur

    # Sync legacy p7_outside_generation_scope and centralized timetable_schedule_config
    legacy_p7 = db.query(SystemSetting).filter(SystemSetting.key == "p7_outside_generation_scope").first()
    if legacy_p7:
        try:
            ldata = json.loads(legacy_p7.value_json or "{}")
        except (ValueError, TypeError):
            ldata = {"enabled": True}
        ldata["duration_minutes"] = dur
        ldata["slot"] = f"{start_str}-{end_str}"
        legacy_p7.value_json = json.dumps(ldata)

    setting = db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first()
    if setting:
        cur = json.loads(setting.value_json or "{}")
        cur.setdefault("p7_config", {})["mode"] = norm_mode
        cur["p7_config"]["duration_minutes"] = dur
        cur["p7_config"]["start_time"] = start_str
        cur["p7_config"]["end_time"] = end_str
        setting.value_json = json.dumps(cur)

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="UPDATE_P7_CONFIG",
            entity_type="TimeSlot",
            entity_id="P7",
            details_json=json.dumps(
                {"mode": norm_mode, "start_time": start_str, "end_time": end_str, "duration_minutes": dur, "auto_rescheduled": auto_rescheduled}
            ),
        )
    )
    db.flush()
    if target_version and auto_rescheduled:
        _refresh_version_counters(db, target_version)
    updated_cfg = ensure_schedule_config(db, term.id)
    db.commit()
    return {
        "allowed": True,
        "conflicts": [],
        "auto_rescheduled": auto_rescheduled,
        "schedule_config": updated_cfg,
    }


def toggle_entire_p7_lock(
    db: Session,
    payload: P7EntireLockRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Option A: Lock or unlock the entire P7 slot globally."""
    term = _active_term(db)
    cfg = ensure_schedule_config(db, term.id)
    setting = db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first()
    cfg["p7_config"]["entire_p7_locked"] = bool(payload.locked)
    if setting:
        setting.value_json = json.dumps(cfg)

    synced_session_ids: list[int] = []
    if payload.sync_sessions:
        ver = _resolve_target_version(db, term.id, payload.version_id)
        if ver:
            for s in (
                db.query(ScheduledSession)
                .filter(ScheduledSession.version_id == ver.id, ScheduledSession.start_period == 7)
                .all()
            ):
                s.is_locked = bool(payload.locked)
                synced_session_ids.append(s.id)

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="LOCK_ENTIRE_P7" if payload.locked else "UNLOCK_ENTIRE_P7",
            entity_type="TimeSlot",
            entity_id="P7",
            details_json=json.dumps({"locked": payload.locked, "synced_session_ids": synced_session_ids}),
        )
    )
    db.commit()
    return {
        "entire_p7_locked": bool(payload.locked),
        "synced_session_ids": synced_session_ids,
        "schedule_config": ensure_schedule_config(db, term.id),
    }


def toggle_p7_block_lock(
    db: Session,
    version_id: int,
    payload: P7BlockLockRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Option B: Lock or unlock an individual P7 block (division + weekday)."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if payload.day_of_week < 0 or payload.day_of_week > 4:
        raise HTTPException(status_code=400, detail="day_of_week must be 0..4")

    if not payload.locked and is_entire_p7_locked(db, version.term_id):
        raise HTTPException(
            status_code=409,
            detail="Entire P7 period is LOCKED. Unlock Entire P7 before unlocking individual P7 blocks.",
        )

    p7_slot = (
        db.query(TimeSlot)
        .filter(
            TimeSlot.term_id == version.term_id,
            TimeSlot.day_of_week == payload.day_of_week,
            TimeSlot.period_no == 7,
        )
        .first()
    )
    if not p7_slot:
        raise HTTPException(status_code=404, detail="P7 TimeSlot not found")

    act = (
        db.query(SpecialActivity)
        .filter(
            SpecialActivity.term_id == version.term_id,
            SpecialActivity.division_id == payload.division_id,
            SpecialActivity.time_slot_id == p7_slot.id,
        )
        .first()
    )
    if not act:
        act = SpecialActivity(
            term_id=version.term_id,
            division_id=payload.division_id,
            time_slot_id=p7_slot.id,
            title="ACTIVITY",
            is_locked=bool(payload.locked),
        )
        db.add(act)
    else:
        act.is_locked = bool(payload.locked)

    p7_sessions = (
        db.query(ScheduledSession)
        .filter(
            ScheduledSession.version_id == version_id,
            ScheduledSession.division_id == payload.division_id,
            ScheduledSession.day_of_week == payload.day_of_week,
            ScheduledSession.start_period == 7,
        )
        .all()
    )
    for s in p7_sessions:
        s.is_locked = bool(payload.locked)

    db.add(
        AuditLog(
            term_id=version.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="LOCK_P7_BLOCK" if payload.locked else "UNLOCK_P7_BLOCK",
            entity_type="SpecialActivity",
            entity_id=f"div{payload.division_id}_d{payload.day_of_week}",
            details_json=json.dumps({"locked": payload.locked, "version_id": version_id}),
        )
    )
    db.commit()
    return {
        "division_id": payload.division_id,
        "day_of_week": payload.day_of_week,
        "locked": bool(payload.locked),
        "updated_session_ids": [s.id for s in p7_sessions],
    }


def replace_p7_block(
    db: Session,
    version_id: int,
    payload: P7BlockReplaceRequest,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Option C: Replace an unlocked P7 block with a subject or custom activity after full clash validation."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    if payload.day_of_week < 0 or payload.day_of_week > 4:
        raise HTTPException(status_code=400, detail="day_of_week must be 0..4")

    cfg = ensure_schedule_config(db, version.term_id)
    p7_cfg = cfg["p7_config"]
    if p7_cfg.get("entire_p7_locked", False):
        msg = "Entire P7 period is LOCKED. Unlock Entire P7 before replacing P7 allocations."
        if payload.dry_run:
            return {"allowed": False, "hard_conflicts": [msg], "warnings": [], "summary_message": msg}
        raise HTTPException(status_code=409, detail={"message": msg, "conflicts": [msg]})

    div = db.query(Division).filter(Division.id == payload.division_id, Division.term_id == version.term_id).first()
    if not div:
        raise HTTPException(status_code=404, detail="Division not found")

    p7_slot = (
        db.query(TimeSlot)
        .filter(
            TimeSlot.term_id == version.term_id,
            TimeSlot.day_of_week == payload.day_of_week,
            TimeSlot.period_no == 7,
        )
        .first()
    )
    if not p7_slot:
        raise HTTPException(status_code=404, detail="P7 TimeSlot not found")

    act = (
        db.query(SpecialActivity)
        .filter(
            SpecialActivity.term_id == version.term_id,
            SpecialActivity.division_id == payload.division_id,
            SpecialActivity.time_slot_id == p7_slot.id,
        )
        .first()
    )
    existing_p7_sessions = (
        db.query(ScheduledSession)
        .filter(
            ScheduledSession.version_id == version_id,
            ScheduledSession.division_id == payload.division_id,
            ScheduledSession.day_of_week == payload.day_of_week,
            ScheduledSession.start_period == 7,
        )
        .all()
    )
    if (act and act.is_locked) or any(s.is_locked for s in existing_p7_sessions):
        msg = f"P7 block for {div.name} on {p7_slot.day_name} is LOCKED and cannot be replaced until unlocked."
        if payload.dry_run:
            return {"allowed": False, "hard_conflicts": [msg], "warnings": [], "summary_message": msg}
        raise HTTPException(status_code=409, detail={"message": msg, "conflicts": [msg]})

    max_p7_dur = int(p7_cfg.get("duration_minutes", 45))
    req_dur_mins = int(payload.duration_minutes) if payload.duration_minutes is not None else max_p7_dur
    if req_dur_mins <= 0 or req_dur_mins > max_p7_dur:
        msg = f"Requested P7 block duration ({req_dur_mins}m) exceeds configured P7 duration ({max_p7_dur}m)."
        if payload.dry_run:
            return {"allowed": False, "hard_conflicts": [msg], "warnings": [], "summary_message": msg}
        raise HTTPException(status_code=409, detail={"message": msg, "conflicts": [msg]})

    kind = ((payload.replacement_kind if payload.kind is None else payload.kind) or "ACTIVITY").upper()
    title_override = (payload.activity_title or payload.custom_label or "").strip()
    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first() if payload.subject_id else None
    req = (
        db.query(TeachingRequirement).filter(TeachingRequirement.id == payload.requirement_id).first()
        if payload.requirement_id
        else None
    )
    if req and not subj:
        subj = db.query(Subject).filter(Subject.id == req.subject_id).first()

    fac_id = payload.faculty_id if payload.faculty_id is not None else (req.faculty_id if req else None)
    fac = db.query(Faculty).filter(Faculty.id == fac_id).first() if fac_id else None
    fac_code = payload.display_faculty_code or (fac.code if fac else (req.display_faculty_code if req else "NONE"))

    grp_id = payload.practical_group_id
    grp = db.query(PracticalGroup).filter(PracticalGroup.id == grp_id).first() if grp_id else None
    room_id = payload.room_id or div.home_classroom_id
    if not room_id:
        fallback_room = db.query(Room).filter(Room.active.is_(True)).first()
        room_id = fallback_room.id if fallback_room else None
    room = db.query(Room).filter(Room.id == room_id).first() if room_id else None

    if kind == "SUBJECT" and not subj and not title_override:
        raise HTTPException(status_code=400, detail="Subject or custom activity label is required for P7 replacement")

    label = title_override or (subj.short_name if subj else "ACTIVITY")

    hard_conflicts: list[str] = []
    warnings: list[str] = []

    other_sessions = (
        db.query(ScheduledSession)
        .filter(ScheduledSession.version_id == version_id, ScheduledSession.day_of_week == payload.day_of_week)
        .all()
    )
    existing_ids = {s.id for s in existing_p7_sessions}
    other_p7 = [
        s for s in other_sessions
        if s.id not in existing_ids and 7 in [s.start_period + o for o in range(s.duration_periods)]
    ]

    if fac_id:
        for osess in other_p7:
            if osess.faculty_id == fac_id or osess.secondary_faculty_id == fac_id:
                hard_conflicts.append(
                    f"Faculty clash — {fac_code} is already allocated in {osess.subject_id or osess.custom_label or 'P7'} at {p7_slot.day_name} P7."
                )

    if room_id:
        for osess in other_p7:
            if osess.room_id == room_id:
                hard_conflicts.append(
                    f"Room clash — Room {room.code if room else room_id} is already occupied at {p7_slot.day_name} P7."
                )

    if grp_id:
        for osess in other_p7:
            if osess.division_id == payload.division_id and (osess.practical_group_id == grp_id or osess.practical_group_id is None):
                hard_conflicts.append(
                    f"Batch clash — {grp.name if grp else grp_id} already has a P7 session on {p7_slot.day_name}."
                )

    # Check faculty commitments on P7
    solver_input = build_solver_input_from_db(db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False)
    if fac_id:
        fac_obj = next((f for f in solver_input.faculty if f.id == fac_id), None)
        if fac_obj:
            for c in fac_obj.commitments:
                if (c.commitment_type == "UNAVAILABLE_DAY" and c.day_of_week == payload.day_of_week) or (
                    c.commitment_type == "BLOCKED_SLOT" and c.day_of_week == payload.day_of_week and c.period_no == 7
                ):
                    hard_conflicts.append(f"Faculty commitment clash — {fac_code} is blocked ({c.title}) on {p7_slot.day_name} P7.")

    # Check academic hours advisory for subjects
    if req:
        cur_hrs = sum(
            s.duration_periods
            for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id, ScheduledSession.requirement_id == req.id).all()
            if s.id not in existing_ids
        )
        gids = json.loads(req.target_group_ids_json or "[]")
        target_hrs = req.weekly_hours * max(1, len(gids))
        if cur_hrs + 1 > target_hrs:
            warnings.append(
                f"Academic hours advisory: adding P7 block brings {label} to {cur_hrs + 1}h (> {target_hrs}h approved load)."
            )

    if hard_conflicts:
        summary = hard_conflicts[0]
        if payload.dry_run:
            return {"allowed": False, "hard_conflicts": hard_conflicts, "warnings": warnings, "summary_message": summary}
        raise HTTPException(status_code=409, detail={"message": summary, "conflicts": hard_conflicts, "warnings": warnings})

    sess_type = (payload.session_type or ("TRAINING" if kind == "ACTIVITY" else (req.session_type if req else "THEORY"))).upper()
    if payload.dry_run:
        return {
            "allowed": True,
            "hard_conflicts": [],
            "warnings": warnings,
            "summary_message": f"Ready to set {div.name} {p7_slot.day_name} P7 -> {label} ({req_dur_mins}m)",
        }

    all_sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    before_snap = _serialize_version_sessions(all_sessions)

    for old in existing_p7_sessions:
        db.delete(old)

    if not act:
        act = SpecialActivity(
            term_id=version.term_id,
            division_id=payload.division_id,
            time_slot_id=p7_slot.id,
            title=label,
        )
        db.add(act)
        db.flush()

    act.title = label
    act.subject_id = subj.id if subj else None
    act.faculty_id = fac.id if fac else None
    act.practical_group_id = grp.id if grp else None
    act.room_id = room.id if room else None
    act.duration_minutes = req_dur_mins
    act.is_locked = bool(payload.lock_after_replace)
    act.custom_label = label

    # Store a linked ScheduledSession whenever SUBJECT or faculty/subject/batch-specific TRAINING is placed
    created_session_id = None
    if kind == "SUBJECT" or fac_id is not None or subj is not None:
        if not room_id:
            raise HTTPException(status_code=400, detail="No active room found for P7 session")
        note_meta = json.dumps({"p7_authorized": True, "duration_minutes": req_dur_mins, "activity_id": act.id})
        new_sess = ScheduledSession(
            version_id=version_id,
            requirement_id=req.id if req else None,
            faculty_id=fac.id if fac else None,
            display_faculty_code=fac_code,
            subject_id=subj.id if subj else None,
            division_id=payload.division_id,
            practical_group_id=grp.id if grp else None,
            room_id=room_id,
            day_of_week=payload.day_of_week,
            start_period=7,
            duration_periods=1,
            session_type=sess_type,
            is_locked=bool(payload.lock_after_replace),
            is_provisional=False,
            attribution_status="CONFIRMED",
            custom_label=label,
            notes=f"[P7_AUTHORIZED] {note_meta}",
        )
        db.add(new_sess)
        db.flush()
        created_session_id = new_sess.id

    db.flush()
    after_snap = _serialize_version_sessions(
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    if before_snap != after_snap:
        record_command_history(
            db,
            term_id=version.term_id,
            version_id=version.id,
            action_type="REPLACE_P7_BLOCK",
            summary=f"Updated P7 ({div.name} {p7_slot.day_name}) -> {label}",
            before_snapshot=before_snap,
            after_snapshot=after_snap,
            actor_username=actor_username,
            actor_role=actor_role,
        )
    _refresh_version_counters(db, version)
    db.add(
        AuditLog(
            term_id=version.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="REPLACE_P7_BLOCK",
            entity_type="SpecialActivity",
            entity_id=str(act.id),
            details_json=json.dumps(
                {
                    "version_id": version_id,
                    "division": div.name,
                    "day": p7_slot.day_name,
                    "kind": kind,
                    "label": label,
                    "faculty": fac_code,
                    "batch": grp.name if grp else None,
                    "duration_minutes": req_dur_mins,
                }
            ),
        )
    )
    db.commit()
    return {
        "allowed": True,
        "hard_conflicts": [],
        "warnings": warnings,
        "activity_id": act.id,
        "session_id": created_session_id,
        "label": label,
        "duration_minutes": req_dur_mins,
    }
