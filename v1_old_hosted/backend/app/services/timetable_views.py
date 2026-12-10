"""Single-source-of-truth projections deriving all 11 views from ScheduledSession."""
from __future__ import annotations

import json
from collections import defaultdict
from sqlalchemy.orm import Session

from app.engine.validator import (
    compute_division_weekly_summary,
    compute_occupancy_metrics,
    compute_room_utilization,
    validate_schedule,
)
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
from app.models.schedule import ScheduleCommandHistory, ScheduleVersion, ScheduledSession, UnscheduledRequirement
from app.models.system import SystemSetting
from app.services.p7_service import ensure_schedule_config, format_12h
from app.services.scheduler_bridge import build_solver_input_from_db


DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def _session_label(s: ScheduledSession, subj_map: dict[int, Subject], group_map: dict[int, PracticalGroup], room_map: dict[int, Room]) -> str:
    subj = subj_map.get(s.subject_id) if s.subject_id else None
    short = (subj.short_name if subj else None) or s.custom_label or "SUBJ"
    rm = room_map.get(s.room_id)
    rcode = rm.code if rm else ""
    grp = group_map.get(s.practical_group_id) if s.practical_group_id else None
    prov = " [PROVISIONAL]" if s.is_provisional else ""
    fac_part = f" ({s.display_faculty_code})" if s.display_faculty_code and s.display_faculty_code != "UNASSIGNED" else ""
    if grp:
        return f"{grp.name}: {short}{fac_part} - {rcode}{prov}"
    return f"{short}{fac_part} - {rcode}{prov}"


def build_version_projections(db: Session, version_id: int) -> dict:
    """Derive Master, Division, Faculty, Lab, Subject-Hours, Unscheduled, Occupancy & Conflict reports."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    term_id = version.term_id

    sessions = db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all()
    unscheduled_rows = db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id == version_id).all()
    divisions = db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).order_by(Division.id).all()
    faculty_list = db.query(Faculty).filter(Faculty.term_id == term_id, Faculty.active.is_(True)).order_by(Faculty.sr_no).all()
    rooms = db.query(Room).filter(Room.active.is_(True)).order_by(Room.room_type, Room.code).all()
    subjects = db.query(Subject).filter(Subject.term_id == term_id).all()
    groups = db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id).all()
    time_slots = db.query(TimeSlot).filter(TimeSlot.term_id == term_id).order_by(TimeSlot.day_of_week, TimeSlot.period_no).all()
    p7_acts = db.query(SpecialActivity).filter(SpecialActivity.term_id == term_id).all()
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id, TeachingRequirement.active.is_(True)).all()

    div_map = {d.id: d for d in divisions}
    fac_map = {f.id: f for f in faculty_list}
    room_map = {r.id: r for r in rooms}
    subj_map = {s.id: s for s in subjects}
    group_map = {g.id: g for g in groups}
    ts_by_id = {t.id: t for t in time_slots}
    sched_cfg = ensure_schedule_config(db, term_id)
    entire_p7_locked = bool(sched_cfg["p7_config"].get("entire_p7_locked", False))
    p7_default_dur = int(sched_cfg["p7_config"].get("duration_minutes", 45))

    p7_sess_by_key: dict[tuple[int, int], ScheduledSession] = {}
    for s in sessions:
        if s.start_period == 7:
            p7_sess_by_key[(s.division_id, s.day_of_week)] = s

    p7_entries: dict[tuple[int, int], dict] = {}
    for act in p7_acts:
        ts = ts_by_id.get(act.time_slot_id)
        if ts and act.division_id and act.division_id in div_map:
            ps = p7_sess_by_key.get((act.division_id, ts.day_of_week))
            fac_obj = fac_map.get(act.faculty_id) if getattr(act, "faculty_id", None) else (fac_map.get(ps.faculty_id) if ps and ps.faculty_id else None)
            subj_obj = subj_map.get(act.subject_id) if getattr(act, "subject_id", None) else (subj_map.get(ps.subject_id) if ps and ps.subject_id else None)
            grp_obj = group_map.get(act.practical_group_id) if getattr(act, "practical_group_id", None) else (group_map.get(ps.practical_group_id) if ps and ps.practical_group_id else None)
            rm_obj = room_map.get(act.room_id) if getattr(act, "room_id", None) else (room_map.get(ps.room_id) if ps else None)
            title = act.title
            if ps:
                short = (subj_obj.short_name if subj_obj else None) or ps.custom_label or act.title
                fac_txt = f" ({ps.display_faculty_code})" if ps.display_faculty_code and ps.display_faculty_code not in ("UNASSIGNED", "NONE", "") else ""
                title = f"{short}{fac_txt}"
            indiv_locked = bool(getattr(act, "is_locked", False)) or (bool(ps.is_locked) if ps else False)
            p7_entries[(act.division_id, ts.day_of_week)] = {
                "id": act.id,
                "activity_id": act.id,
                "session_id": ps.id if ps else None,
                "division_id": act.division_id,
                "division_name": div_map[act.division_id].name,
                "day_of_week": ts.day_of_week,
                "day_name": DAY_NAMES[ts.day_of_week],
                "title": title,
                "subject_id": act.subject_id if getattr(act, "subject_id", None) is not None else (ps.subject_id if ps else None),
                "subject_code": subj_obj.code if subj_obj else None,
                "faculty_id": act.faculty_id if getattr(act, "faculty_id", None) is not None else (ps.faculty_id if ps else None),
                "faculty_code": fac_obj.code if fac_obj else (ps.display_faculty_code if ps else None),
                "practical_group_id": act.practical_group_id if getattr(act, "practical_group_id", None) is not None else (ps.practical_group_id if ps else None),
                "practical_group_name": grp_obj.name if grp_obj else None,
                "room_id": act.room_id if getattr(act, "room_id", None) is not None else (ps.room_id if ps else None),
                "room_code": rm_obj.code if rm_obj else None,
                "duration_minutes": getattr(act, "duration_minutes", None) or p7_default_dur,
                "is_locked": indiv_locked or entire_p7_locked,
                "individual_locked": indiv_locked,
                "custom_label": getattr(act, "custom_label", None),
                "notes": act.notes or "",
            }

    for (div_id, day_idx), ps in p7_sess_by_key.items():
        if (div_id, day_idx) not in p7_entries and div_id in div_map:
            subj_obj = subj_map.get(ps.subject_id) if ps.subject_id else None
            fac_obj = fac_map.get(ps.faculty_id) if ps.faculty_id else None
            grp_obj = group_map.get(ps.practical_group_id) if ps.practical_group_id else None
            rm_obj = room_map.get(ps.room_id)
            short = (subj_obj.short_name if subj_obj else None) or ps.custom_label or "Activity"
            fac_txt = f" ({ps.display_faculty_code})" if ps.display_faculty_code and ps.display_faculty_code not in ("UNASSIGNED", "NONE", "") else ""
            p7_entries[(div_id, day_idx)] = {
                "id": None,
                "activity_id": None,
                "session_id": ps.id,
                "division_id": div_id,
                "division_name": div_map[div_id].name,
                "day_of_week": day_idx,
                "day_name": DAY_NAMES[day_idx],
                "title": f"{short}{fac_txt}",
                "subject_id": ps.subject_id,
                "subject_code": subj_obj.code if subj_obj else None,
                "faculty_id": ps.faculty_id,
                "faculty_code": fac_obj.code if fac_obj else ps.display_faculty_code,
                "practical_group_id": ps.practical_group_id,
                "practical_group_name": grp_obj.name if grp_obj else None,
                "room_id": ps.room_id,
                "room_code": rm_obj.code if rm_obj else None,
                "duration_minutes": p7_default_dur,
                "is_locked": bool(ps.is_locked) or entire_p7_locked,
                "individual_locked": bool(ps.is_locked),
                "custom_label": ps.custom_label,
                "notes": ps.notes or "",
            }

    # Rebuild SolverInput & snapshots for live validation/metrics even after manual edits
    solver_input = build_solver_input_from_db(db=db, term_id=term_id, base_version_id=version_id, locked_only=False)
    snaps = solver_input.baseline_sessions
    occupancy = compute_occupancy_metrics(solver_input, snaps)
    # Recompute room utilization with live P7 SpecialActivity labels and break metadata
    occupancy.room_utilization = compute_room_utilization(
        solver_input,
        snaps,
        p7_activities=p7_entries,
    )
    from app.engine.contracts import SolverUnscheduledItem

    # Recompute unscheduled dynamically from current ScheduledSession rows + active TeachingRequirements
    sched_hours_by_req: dict[int, int] = defaultdict(int)
    for s in sessions:
        if s.requirement_id is not None:
            sched_hours_by_req[s.requirement_id] += s.duration_periods

    live_unscheduled: list[dict] = []
    unsched_items_for_check: list[SolverUnscheduledItem] = []
    for req in reqs:
        if req.is_excluded or getattr(req, "is_supplementary", False) or req.division_id is None:
            continue
        gids = json.loads(req.target_group_ids_json or "[]")
        req_total = req.weekly_hours * max(1, len(gids))
        sched_total = sched_hours_by_req[req.id]
        rem = req_total - sched_total
        if rem > 0:
            subj = subj_map.get(req.subject_id)
            div = div_map.get(req.division_id)
            st = "UNSCHEDULED" if sched_total == 0 else "PARTIALLY SCHEDULED"
            reason = (
                f"{div.name if div else ''} regular P1-P6 weekly capacity (30 slots) exceeded or requirement altered manually."
            )
            item = SolverUnscheduledItem(
                requirement_id=req.id,
                division_name=div.name if div else "",
                subject_name=subj.name if subj else "",
                faculty_display=req.display_faculty_code,
                session_type=req.session_type,
                target_group_labels=req.target_group_labels,
                required_hours=req_total,
                scheduled_hours=sched_total,
                remaining_hours=rem,
                status=st,
                reason=reason,
            )
            unsched_items_for_check.append(item)
            live_unscheduled.append(item.model_dump())

    cross_check = validate_schedule(solver_input, snaps, unsched_items_for_check)
    weekly_summary = compute_division_weekly_summary(solver_input, snaps, unsched_items_for_check)

    # Period metadata (P1..P7)
    period_headers = []
    seen_p = set()
    for ts in time_slots:
        if ts.period_no not in seen_p:
            seen_p.add(ts.period_no)
            period_headers.append(
                {
                    "period_no": ts.period_no,
                    "label": f"P{ts.period_no}",
                    "start_time": ts.start_time,
                    "end_time": ts.end_time,
                    "duration_minutes": ts.duration_minutes,
                    "slot_category": ts.slot_category,
                    "is_schedulable": ts.is_schedulable,
                    "time_range_24h": f"{ts.start_time}–{ts.end_time}",
                    "time_range_12h": f"{format_12h(ts.start_time)} – {format_12h(ts.end_time)}",
                }
            )

    def serialize_session(s: ScheduledSession) -> dict:
        subj = subj_map.get(s.subject_id) if s.subject_id else None
        div = div_map.get(s.division_id)
        grp = group_map.get(s.practical_group_id) if s.practical_group_id else None
        rm = room_map.get(s.room_id)
        fac = fac_map.get(s.faculty_id) if s.faculty_id else None
        return {
            "id": s.id,
            "requirement_id": s.requirement_id,
            "faculty_id": s.faculty_id,
            "secondary_faculty_id": s.secondary_faculty_id,
            "display_faculty_code": s.display_faculty_code,
            "faculty_color_hex": (fac.color_hex or "#1E3A5F") if fac else "#475569",
            "attribution_status": s.attribution_status,
            "subject_id": s.subject_id,
            "subject_name": subj.name if subj else (s.custom_label or ""),
            "subject_short_name": subj.short_name if subj else (s.custom_label or ""),
            "custom_label": s.custom_label,
            "division_id": s.division_id,
            "division_name": div.name if div else "",
            "practical_group_id": s.practical_group_id,
            "practical_group_name": grp.name if grp else None,
            "room_id": s.room_id,
            "room_code": rm.code if rm else "",
            "day_of_week": s.day_of_week,
            "day_name": DAY_NAMES[s.day_of_week],
            "start_period": s.start_period,
            "duration_periods": s.duration_periods,
            "session_type": s.session_type,
            "is_locked": s.is_locked,
            "is_provisional": s.is_provisional,
            "batch_scheduling_mode": (getattr(subj, "batch_scheduling_mode", "COORDINATED") if subj else "COORDINATED") or "COORDINATED",
            "sync_group_id": s.sync_group_id,
            "split_group_id": s.split_group_id,
            "split_part_index": s.split_part_index,
            "notes": s.notes,
            "label": _session_label(s, subj_map, group_map, room_map),
        }

    serialized_sessions = [serialize_session(s) for s in sessions]
    history_rows = (
        db.query(ScheduleCommandHistory)
        .filter(ScheduleCommandHistory.version_id == version_id)
        .order_by(ScheduleCommandHistory.id.desc())
        .limit(40)
        .all()
    )

    # Subject-wise scheduled hours report (active + excluded rows)
    all_reqs_including_excluded = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id).all()
    subject_report = []
    for req in all_reqs_including_excluded:
        if not req.active and not req.is_excluded:
            continue
        subj = subj_map.get(req.subject_id)
        div = div_map.get(req.division_id) if req.division_id else None
        gids = json.loads(req.target_group_ids_json or "[]")
        req_total = 0 if req.is_excluded else req.weekly_hours * max(1, len(gids))
        sched_total = 0 if req.is_excluded else sched_hours_by_req[req.id]
        if req.is_excluded:
            status = "EXCLUDED"
        elif getattr(req, "is_supplementary", False):
            status = "SUPPLEMENTARY"
        elif req.attribution_status == "PENDING_VERIFICATION":
            status = "PENDING VERIFICATION" if sched_total == req_total else "PARTIALLY SCHEDULED"
        elif sched_total == 0:
            status = "UNSCHEDULED"
        elif sched_total < req_total:
            status = "PARTIALLY SCHEDULED"
        elif req.is_provisional:
            status = "PROVISIONAL"
        else:
            status = "COMPLETE"

        subject_report.append(
            {
                "requirement_id": req.id,
                "division_name": div.name if div else "COMP (External)",
                "subject_code": subj.code if subj else "",
                "subject_name": subj.name if subj else "",
                "faculty_display": req.display_faculty_code,
                "session_type": req.session_type,
                "target_groups": req.target_group_labels,
                "approved_load_hours": req_total,
                "scheduled_hours": sched_total,
                "remaining_hours": max(0, req_total - sched_total),
                "syllabus_hours": req.syllabus_hours,
                "syllabus_diff_flag": req.syllabus_diff_flag,
                "syllabus_diff_note": req.syllabus_diff_note,
                "attribution_status": req.attribution_status,
                "is_supplementary": bool(getattr(req, "is_supplementary", False)),
                "status": status,
            }
        )

    term_obj = db.query(AcademicTerm).filter(AcademicTerm.id == term_id).first()
    sig_row = db.query(SystemSetting).filter(SystemSetting.key == "export_signatories").first()
    sigs = {"tt_incharge": "", "hod": "", "dean_academics": "", "wef_date": ""}
    if sig_row and sig_row.value_json:
        try:
            sigs.update(json.loads(sig_row.value_json))
        except (ValueError, TypeError):
            pass
    sem_label = "Sem - II" if not term_obj or term_obj.semester_type.upper() == "EVEN" else "Sem - I"
    ay = term_obj.academic_year if term_obj else ""
    institution_meta = {
        "department": "Department of Electronics & Telecommunication",
        "college": "KJEI's TRINITY ACADEMY OF ENGINEERING, PUNE",
        "academic_year": ay,
        "semester_label": sem_label,
        "semester_line": f"{sem_label} (Academic Year {ay})" if ay else sem_label,
        "rev": f"Rev {int(version.version_number):02d}",
        "wef_date": (sigs.get("wef_date") or "").strip(),
        "tt_incharge": (sigs.get("tt_incharge") or "").strip(),
        "hod": (sigs.get("hod") or "").strip(),
        "dean_academics": (sigs.get("dean_academics") or "").strip(),
    }

    return {
        "version": {
            "id": version.id,
            "version_number": version.version_number,
            "name": version.name,
            "status": version.status,
            "version_type": version.version_type,
            "is_approved": getattr(version, "is_approved", False),
            "parent_version_id": version.parent_version_id,
            "solver_status": version.solver_status,
            "solve_time_ms": version.solve_time_ms,
            "total_required_hours": sum(m.required_hours for m in occupancy.division_metrics),
            "total_scheduled_hours": sum(m.scheduled_hours for m in occupancy.division_metrics),
            "total_unscheduled_hours": sum(u["remaining_hours"] for u in live_unscheduled),
            "hard_conflicts_count": len(cross_check.hard_conflicts),
            "created_by": version.created_by,
            "created_at": version.created_at.isoformat() if version.created_at else None,
        },
        "institution_meta": institution_meta,
        "periods": period_headers,
        "breaks": sched_cfg["breaks"],
        "p7_config": sched_cfg["p7_config"],
        "schedule_config": sched_cfg,
        "days": DAY_NAMES,
        "divisions": [{"id": d.id, "name": d.name, "year_level": d.year_level, "home_room_code": room_map[d.home_classroom_id].code if d.home_classroom_id in room_map else None} for d in divisions],
        "subjects": [{"id": s.id, "code": s.code, "short_name": s.short_name, "name": s.name} for s in subjects],
        "faculty": [{"id": f.id, "code": f.code, "full_name": f.full_name, "color_hex": f.color_hex or "#1E3A5F"} for f in faculty_list],
        "labs": [{"id": r.id, "code": r.code, "name": r.name} for r in rooms if r.room_type == "LAB"],
        "rooms": [
            {
                "id": r.id,
                "code": r.code,
                "name": r.name,
                "room_type": r.room_type,
                "capacity": r.capacity,
                "floor": r.floor,
                "active": r.active,
                "home_division_name": next((d.name for d in divisions if d.home_classroom_id == r.id), ""),
            }
            for r in rooms
        ],
        "sessions": serialized_sessions,
        "p7_activities": [val for _, val in sorted(p7_entries.items())],
        "subject_hours_report": subject_report,
        "unscheduled_report": live_unscheduled,
        "occupancy": occupancy.model_dump(),
        "weekly_summary": [w.model_dump() for w in weekly_summary],
        "cross_check": cross_check.model_dump(),
        "persisted_unscheduled_count": len(unscheduled_rows),
        "history": {
            "can_undo": any(not h.is_undone for h in history_rows),
            "can_redo": any(h.is_undone for h in history_rows),
            "entries": [
                {
                    "id": h.id,
                    "action_type": h.action_type,
                    "summary": h.summary,
                    "is_undone": h.is_undone,
                    "actor_username": h.actor_username,
                    "created_at": h.created_at.isoformat() if h.created_at else None,
                }
                for h in history_rows
            ],
        },
    }
