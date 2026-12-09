"""Faculty workload analysis, color coding, absence tracking, and intelligent substitution engine."""
from __future__ import annotations

import json
from collections import defaultdict
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.engine.validator import evaluate_move_impact
from app.models.academic import (
    Division,
    Faculty,
    FacultyAbsence,
    FacultyCommitment,
    Room,
    Subject,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import (
    FacultySubstitution,
    ScheduleVersion,
    ScheduledSession,
)
from app.models.system import SystemSetting
from app.services.editor_service import (
    _refresh_version_counters,
    _serialize_version_sessions,
    record_command_history,
)
from app.services.scheduler_bridge import build_solver_input_from_db

DAY_SHORT_NAMES = ["MON", "TUE", "WED", "THU", "FRI"]


def _get_thresholds(db: Session) -> dict:
    row = db.query(SystemSetting).filter(SystemSetting.key == "workload_thresholds").first()
    if row and row.value_json:
        try:
            return json.loads(row.value_json)
        except (ValueError, TypeError):
            pass
    return {"max_daily_hours": 4, "max_weekly_hours": 20, "max_consecutive_hours": 3, "allow_yellow_warnings": True}


def build_faculty_management_report(db: Session, term_id: int, version_id: int | None = None) -> dict:
    """Compute per-faculty workload analytics, free availability slots, absences & substitution logs."""
    thresholds = _get_thresholds(db)
    fac_list = db.query(Faculty).filter(Faculty.term_id == term_id, Faculty.active.is_(True)).order_by(Faculty.sr_no).all()
    absences = db.query(FacultyAbsence).filter(FacultyAbsence.term_id == term_id, FacultyAbsence.active.is_(True)).order_by(FacultyAbsence.id.desc()).all()
    commitments = db.query(FacultyCommitment).filter(FacultyCommitment.term_id == term_id, FacultyCommitment.active.is_(True)).all()
    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == term_id).all()}
    rooms = {r.id: r for r in db.query(Room).all()}

    if version_id is None:
        v = (
            db.query(ScheduleVersion)
            .filter(ScheduleVersion.term_id == term_id, ScheduleVersion.status == "PUBLISHED")
            .order_by(ScheduleVersion.version_number.desc())
            .first()
        )
        version_id = v.id if v else None

    sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all()
        if version_id
        else []
    )

    abs_by_fac: dict[int, list] = defaultdict(list)
    for a in absences:
        abs_by_fac[a.faculty_id].append(
            {
                "id": a.id,
                "absence_type": a.absence_type,
                "day_of_week": a.day_of_week,
                "day_name": DAY_SHORT_NAMES[a.day_of_week] if a.day_of_week is not None and 0 <= a.day_of_week < 5 else "ALL",
                "period_no": a.period_no,
                "start_date": a.start_date,
                "end_date": a.end_date,
                "reason": a.reason,
            }
        )

    blocked_by_fac: dict[int, set[tuple[int, int]]] = defaultdict(set)
    for c in commitments:
        if c.commitment_type == "BLOCKED_SLOT" and c.day_of_week is not None and c.period_no is not None:
            blocked_by_fac[c.faculty_id].add((c.day_of_week, c.period_no))
        elif c.commitment_type == "UNAVAILABLE_DAY" and c.day_of_week is not None:
            for p in range(1, 7):
                blocked_by_fac[c.faculty_id].add((c.day_of_week, p))
    for a in absences:
        if a.absence_type == "ABSENT_DAY" and a.day_of_week is not None:
            for p in range(1, 7):
                blocked_by_fac[a.faculty_id].add((a.day_of_week, p))
        elif a.absence_type == "ABSENT_SLOTS" and a.day_of_week is not None and a.period_no is not None:
            blocked_by_fac[a.faculty_id].add((a.day_of_week, a.period_no))
        elif a.absence_type == "ABSENT_RANGE":
            for d in range(5):
                for p in range(1, 7):
                    blocked_by_fac[a.faculty_id].add((d, p))

    profiles: list[dict] = []
    for f in fac_list:
        f_sessions = [s for s in sessions if s.faculty_id == f.id or s.secondary_faculty_id == f.id]
        daily_hours = {d: 0 for d in DAY_SHORT_NAMES}
        busy_slots: set[tuple[int, int]] = set()
        lec_cnt = 0
        prac_cnt = 0
        assigned_classes: set[str] = set()
        assigned_labs: set[str] = set()

        for s in f_sessions:
            dn = DAY_SHORT_NAMES[s.day_of_week]
            daily_hours[dn] += s.duration_periods
            for off in range(s.duration_periods):
                busy_slots.add((s.day_of_week, s.start_period + off))
            if s.session_type == "PRACTICAL":
                prac_cnt += 1
                rm = rooms.get(s.room_id)
                if rm and rm.room_type == "LAB":
                    assigned_labs.add(rm.code)
            else:
                lec_cnt += 1
            dv = divs.get(s.division_id)
            if dv:
                assigned_classes.add(dv.name)

        available_slots = []
        unavailable_slots = blocked_by_fac.get(f.id, set())
        for d_idx, dn in enumerate(DAY_SHORT_NAMES):
            for p in range(1, 7):
                if (d_idx, p) not in busy_slots and (d_idx, p) not in unavailable_slots:
                    available_slots.append({"day_of_week": d_idx, "day_name": dn, "period_no": p})

        weekly_hours = sum(s.duration_periods for s in f_sessions)
        d_thr = f.max_daily_hours or int(thresholds.get("max_daily_hours", 4))
        w_thr = f.max_weekly_hours or int(thresholds.get("max_weekly_hours", 20))
        c_thr = f.max_consecutive_hours or int(thresholds.get("max_consecutive_hours", 3))

        # Check max consecutive hours run
        max_consec = 0
        for d_idx in range(5):
            ps = sorted(p for (dd, p) in busy_slots if dd == d_idx)
            run = 0
            prev = -10
            for p in ps:
                run = run + 1 if p == prev + 1 else 1
                prev = p
                if run > max_consec:
                    max_consec = run

        flags: list[str] = []
        if any(h > d_thr for h in daily_hours.values()):
            flags.append("EXCESS_DAILY_WORKLOAD")
        if weekly_hours > w_thr:
            flags.append("EXCESS_WEEKLY_WORKLOAD")
        if max(daily_hours.values()) - min(daily_hours.values()) >= 4:
            flags.append("UNEVEN_DISTRIBUTION")
        if max_consec > c_thr:
            flags.append("EXCESSIVE_CONSECUTIVE")
        if weekly_hours <= w_thr - 4 and len(available_slots) >= 6 and not abs_by_fac[f.id]:
            flags.append("HAS_AVAILABILITY")

        profiles.append(
            {
                "id": f.id,
                "code": f.code,
                "full_name": f.full_name,
                "color_hex": f.color_hex or "#1E3A5F",
                "weekly_teaching_hours": weekly_hours,
                "distinct_slot_hours": len(busy_slots),
                "project_seminar_hours": f.project_seminar_hours,
                "daily_hours": daily_hours,
                "lecture_count": lec_cnt,
                "practical_count": prac_cnt,
                "assigned_classes": sorted(assigned_classes),
                "assigned_labs": sorted(assigned_labs),
                "available_periods_count": len(available_slots),
                "available_slots": available_slots,
                "unallocated_availability_hours": max(0, 30 - len(busy_slots) - len(unavailable_slots)),
                "max_consecutive_hours": max_consec,
                "absences": abs_by_fac[f.id],
                "workload_flags": flags,
                "thresholds": {"daily": d_thr, "weekly": w_thr, "consecutive": c_thr},
            }
        )

    subs = (
        db.query(FacultySubstitution)
        .filter(FacultySubstitution.term_id == term_id)
        .order_by(FacultySubstitution.id.desc())
        .all()
    )
    fac_map = {f.id: f for f in fac_list}
    sub_report = [
        {
            "id": sb.id,
            "version_id": sb.version_id,
            "absence_id": sb.absence_id,
            "session_id": sb.session_id,
            "original_faculty": fac_map[sb.original_faculty_id].full_name if sb.original_faculty_id in fac_map else str(sb.original_faculty_id),
            "original_code": fac_map[sb.original_faculty_id].code if sb.original_faculty_id in fac_map else "",
            "replacement_faculty": fac_map[sb.replacement_faculty_id].full_name if sb.replacement_faculty_id in fac_map else str(sb.replacement_faculty_id),
            "replacement_code": fac_map[sb.replacement_faculty_id].code if sb.replacement_faculty_id in fac_map else "",
            "day_name": DAY_SHORT_NAMES[sb.day_of_week],
            "start_period": sb.start_period,
            "status": sb.status,
            "notes": sb.notes,
            "created_at": sb.created_at.isoformat() if sb.created_at else None,
        }
        for sb in subs
    ]

    return {"thresholds": thresholds, "profiles": profiles, "substitutions": sub_report}


def analyze_absence_and_suggestions(db: Session, version_id: int, absence_id: int) -> dict:
    """Identify affected sessions for an absence and rank valid conflict-free replacement candidates."""
    absence = db.query(FacultyAbsence).filter(FacultyAbsence.id == absence_id).first()
    if not absence:
        raise HTTPException(status_code=404, detail="FacultyAbsence not found")
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == version.term_id, TeachingRequirement.is_excluded.is_(False)).all()
    subjs = {s.id: s for s in db.query(Subject).filter(Subject.term_id == version.term_id).all()}
    fac_list = db.query(Faculty).filter(Faculty.term_id == version.term_id, Faculty.active.is_(True)).all()
    fac_map = {f.id: f for f in fac_list}

    # Subject qualifications: faculty teaching the same subject anywhere in the dept
    fac_subjects: dict[int, set[int]] = defaultdict(set)
    fac_categories: dict[int, set[str]] = defaultdict(set)
    for r in reqs:
        if r.faculty_id is not None:
            fac_subjects[r.faculty_id].add(r.subject_id)
        if r.secondary_faculty_id is not None:
            fac_subjects[r.secondary_faculty_id].add(r.subject_id)
        if r.faculty_id is not None and r.subject_id in subjs:
            fac_categories[r.faculty_id].add(subjs[r.subject_id].year_level)

    # Active faculty workload counts & blocked sets
    weekly_hrs_by_fac: dict[int, int] = defaultdict(int)
    for s in solver_input.baseline_sessions:
        if s.faculty_id is not None:
            weekly_hrs_by_fac[s.faculty_id] += s.duration_periods
        if s.secondary_faculty_id is not None:
            weekly_hrs_by_fac[s.secondary_faculty_id] += s.duration_periods

    affected_items: list[dict] = []
    for s in solver_input.baseline_sessions:
        if s.faculty_id != absence.faculty_id and s.secondary_faculty_id != absence.faculty_id:
            continue
        periods = [s.start_period + off for off in range(s.duration_periods)]
        hits = (
            absence.absence_type == "ABSENT_RANGE"
            or (absence.absence_type == "ABSENT_DAY" and s.day_of_week == absence.day_of_week)
            or (absence.absence_type == "ABSENT_SLOTS" and s.day_of_week == absence.day_of_week and absence.period_no in periods)
        )
        if not hits:
            continue

        candidates: list[dict] = []
        subj_year = subjs[s.subject_id].year_level if s.subject_id in subjs else ""

        if not s.is_locked:
            for cand in fac_list:
                if cand.id == absence.faculty_id:
                    continue
                same_subject = s.subject_id in fac_subjects[cand.id]
                same_year = subj_year in fac_categories[cand.id]

                # Simulate reassignment in memory using centralized live validator.
                # Clear unresolved absence hits on OTHER sessions of the same absent faculty so
                # ranking candidates for session `s` is not blocked by sibling absent slots.
                other_absent_ids = {
                    bs.session_id
                    for bs in solver_input.baseline_sessions
                    if bs.session_id != s.session_id
                    and (bs.faculty_id == absence.faculty_id or bs.secondary_faculty_id == absence.faculty_id)
                    and (
                        absence.absence_type == "ABSENT_RANGE"
                        or (absence.absence_type == "ABSENT_DAY" and bs.day_of_week == absence.day_of_week)
                        or (
                            absence.absence_type == "ABSENT_SLOTS"
                            and bs.day_of_week == absence.day_of_week
                            and absence.period_no in [bs.start_period + o for o in range(bs.duration_periods)]
                        )
                    )
                }
                sim_base = []
                tentative = []
                for bs in solver_input.baseline_sessions:
                    b_copy = bs.model_copy()
                    if bs.session_id in other_absent_ids:
                        b_copy.faculty_id = None
                        b_copy.secondary_faculty_id = None
                    sim_base.append(b_copy)

                    u = b_copy.model_copy()
                    if bs.session_id == s.session_id:
                        u.faculty_id = cand.id
                        u.secondary_faculty_id = None
                        u.display_faculty_code = cand.code
                    tentative.append(u)

                res = evaluate_move_impact(
                    solver_input,
                    sim_base,
                    tentative,
                    summary_context=f"Substitute {cand.code} on {DAY_SHORT_NAMES[s.day_of_week]} P{s.start_period}",
                )
                if res.allowed:
                    elig_score = 2 if same_subject else (1 if same_year else 0)
                    candidates.append(
                        {
                            "faculty_id": cand.id,
                            "code": cand.code,
                            "full_name": cand.full_name,
                            "color_hex": cand.color_hex or "#1E3A5F",
                            "current_weekly_hours": weekly_hrs_by_fac[cand.id],
                            "eligibility_label": (
                                "Exact Subject Specialist"
                                if same_subject
                                else ("Same Year-Level Faculty" if same_year else "Available Department Faculty")
                            ),
                            "validation_status": res.status,
                            "warnings": [w.explanation for w in res.warnings],
                            "rank_score": (elig_score * 100) - weekly_hrs_by_fac[cand.id] - (5 if res.status == "YELLOW" else 0),
                        }
                    )

            candidates.sort(key=lambda c: c["rank_score"], reverse=True)

        affected_items.append(
            {
                "session_id": s.session_id,
                "division_name": s.division_name,
                "subject_name": s.subject_name,
                "subject_short_name": s.subject_short_name,
                "session_type": s.session_type,
                "practical_group_name": s.practical_group_name,
                "day_name": DAY_SHORT_NAMES[s.day_of_week],
                "start_period": s.start_period,
                "duration_periods": s.duration_periods,
                "room_code": s.room_code,
                "is_locked": s.is_locked,
                "candidates": candidates,
            }
        )

    orig = fac_map.get(absence.faculty_id)
    return {
        "absence": {
            "id": absence.id,
            "faculty_id": absence.faculty_id,
            "faculty_code": orig.code if orig else "",
            "faculty_name": orig.full_name if orig else "",
            "absence_type": absence.absence_type,
            "day_name": DAY_SHORT_NAMES[absence.day_of_week] if absence.day_of_week is not None else "RANGE",
            "reason": absence.reason,
        },
        "affected_sessions": affected_items,
    }


def apply_faculty_substitutions(
    db: Session,
    version_id: int,
    absence_id: int | None,
    assignments: list[dict],
    *,
    allow_locked: bool = False,
    notes: str = "",
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Validate and apply faculty substitutions atomically with full history + substitution audit."""
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    all_sessions = (
        db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).order_by(ScheduledSession.id).all()
    )
    sess_by_id = {s.id: s for s in all_sessions}
    fac_by_id = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == version.term_id).all()}

    assign_map: dict[int, int] = {}
    for a in assignments:
        sid = int(a["session_id"])
        rfid = int(a["replacement_faculty_id"])
        if sid not in sess_by_id or rfid not in fac_by_id:
            raise HTTPException(status_code=404, detail=f"Invalid session_id={sid} or replacement_faculty_id={rfid}")
        if sess_by_id[sid].is_locked and not allow_locked:
            raise HTTPException(
                status_code=409,
                detail=f"Session #{sid} is LOCKED and protected from automatic substitution.",
            )
        assign_map[sid] = rfid

    solver_input = build_solver_input_from_db(
        db=db, term_id=version.term_id, base_version_id=version_id, locked_only=False
    )
    orig_fac_ids = {
        fid
        for sid in assign_map
        for fid in (sess_by_id[sid].faculty_id, sess_by_id[sid].secondary_faculty_id)
        if fid is not None
    }
    sim_base = []
    tentative = []
    for snap in solver_input.baseline_sessions:
        b_copy = snap.model_copy()
        if snap.session_id not in assign_map and (
            snap.faculty_id in orig_fac_ids or snap.secondary_faculty_id in orig_fac_ids
        ):
            # Ignore remaining un-substituted absence hits of the same faculty so partial replacement saves succeed
            b_copy.faculty_id = None
            b_copy.secondary_faculty_id = None
        sim_base.append(b_copy)

        upd = b_copy.model_copy()
        if snap.session_id in assign_map:
            rf = fac_by_id[assign_map[snap.session_id]]
            upd.faculty_id = rf.id
            upd.secondary_faculty_id = None
            upd.display_faculty_code = rf.code
        tentative.append(upd)

    validation = evaluate_move_impact(
        solver_input, sim_base, tentative, summary_context=f"Applied {len(assign_map)} substitution(s)"
    )
    if not validation.allowed:
        raise HTTPException(
            status_code=409,
            detail={
                "message": validation.summary_message,
                "conflicts": [e.explanation for e in validation.hard_errors],
                "validation": validation.model_dump(),
            },
        )

    before_snap = _serialize_version_sessions(all_sessions)
    for sid, rfid in assign_map.items():
        row = sess_by_id[sid]
        orig_id = row.faculty_id or rfid
        rf = fac_by_id[rfid]
        row.faculty_id = rf.id
        row.secondary_faculty_id = None
        row.display_faculty_code = rf.code
        db.add(
            FacultySubstitution(
                term_id=version.term_id,
                version_id=version.id,
                absence_id=absence_id,
                session_id=row.id,
                original_faculty_id=orig_id,
                replacement_faculty_id=rf.id,
                day_of_week=row.day_of_week,
                start_period=row.start_period,
                status="APPLIED",
                notes=notes,
                created_by=actor_username,
            )
        )

    db.flush()
    after_snap = _serialize_version_sessions(all_sessions)
    record_command_history(
        db,
        term_id=version.term_id,
        version_id=version.id,
        action_type="FACULTY_SUBSTITUTION",
        summary=f"Reassigned {len(assign_map)} session(s) due to faculty absence",
        before_snapshot=before_snap,
        after_snapshot=after_snap,
        actor_username=actor_username,
        actor_role=actor_role,
    )
    _refresh_version_counters(db, version)
    db.commit()
    return {"applied_count": len(assign_map), "validation": validation.model_dump()}
