"""Bridge between SQLAlchemy database models and the decoupled CP-SAT engine."""
from __future__ import annotations

import json
from sqlalchemy.orm import Session

from app.engine.contracts import (
    SolverConfig,
    SolverDivision,
    SolverFaculty,
    SolverFacultyCommitment,
    SolverGroup,
    SolverInput,
    SolverOutput,
    SolverRoom,
    SolverRoomPreference,
    SolverSessionSnapshot,
    SolverTaskRequirement,
    SolverWorkingPeriod,
)
from app.engine.solver import solve_timetable
from app.models.academic import (
    AcademicTerm,
    Division,
    Faculty,
    FacultyAbsence,
    FacultyCommitment,
    PracticalGroup,
    Room,
    Subject,
    SubjectRoomPreference,
    TimeSlot,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduleVersion, ScheduledSession, UnscheduledRequirement
from app.models.system import AuditLog, SystemSetting


def build_solver_input_from_db(
    db: Session,
    term_id: int,
    base_version_id: int | None = None,
    locked_only: bool = True,
    config: SolverConfig | None = None,
) -> SolverInput:
    """Assemble a JSON-serializable SolverInput snapshot from the database."""
    term = db.query(AcademicTerm).filter(AcademicTerm.id == term_id).one()
    rooms = db.query(Room).filter(Room.active.is_(True)).order_by(Room.code).all()
    divisions = db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).order_by(Division.id).all()
    groups = db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id, PracticalGroup.active.is_(True)).order_by(PracticalGroup.id).all()
    faculty_list = db.query(Faculty).filter(Faculty.term_id == term_id, Faculty.active.is_(True)).order_by(Faculty.sr_no).all()
    commitments = db.query(FacultyCommitment).filter(FacultyCommitment.term_id == term_id, FacultyCommitment.active.is_(True)).all()
    prefs = db.query(SubjectRoomPreference).filter(SubjectRoomPreference.term_id == term_id).all()
    subjects_by_id = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term_id).all()}
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id, TeachingRequirement.active.is_(True)).order_by(TeachingRequirement.id).all()
    time_slots = (
        db.query(TimeSlot)
        .filter(TimeSlot.term_id == term_id)
        .order_by(TimeSlot.day_of_week, TimeSlot.period_no)
        .all()
    )

    divs_by_id = {d.id: d for d in divisions}
    groups_by_id = {g.id: g for g in groups}
    rooms_by_id = {r.id: r for r in rooms}

    comm_by_fac: dict[int, list[SolverFacultyCommitment]] = {}
    for c in commitments:
        comm_by_fac.setdefault(c.faculty_id, []).append(
            SolverFacultyCommitment(
                faculty_id=c.faculty_id,
                commitment_type=c.commitment_type,
                day_of_week=c.day_of_week,
                period_no=c.period_no,
                weekly_hours=c.weekly_hours,
            )
        )
    absences = db.query(FacultyAbsence).filter(FacultyAbsence.term_id == term_id, FacultyAbsence.active.is_(True)).all()
    for ab in absences:
        if ab.absence_type == "ABSENT_DAY" and ab.day_of_week is not None:
            comm_by_fac.setdefault(ab.faculty_id, []).append(
                SolverFacultyCommitment(
                    faculty_id=ab.faculty_id,
                    commitment_type="UNAVAILABLE_DAY",
                    day_of_week=ab.day_of_week,
                )
            )
        elif ab.absence_type == "ABSENT_SLOTS" and ab.day_of_week is not None and ab.period_no is not None:
            comm_by_fac.setdefault(ab.faculty_id, []).append(
                SolverFacultyCommitment(
                    faculty_id=ab.faculty_id,
                    commitment_type="BLOCKED_SLOT",
                    day_of_week=ab.day_of_week,
                    period_no=ab.period_no,
                )
            )
        elif ab.absence_type == "ABSENT_RANGE":
            for d in range(5):
                comm_by_fac.setdefault(ab.faculty_id, []).append(
                    SolverFacultyCommitment(
                        faculty_id=ab.faculty_id,
                        commitment_type="UNAVAILABLE_DAY",
                        day_of_week=d,
                    )
                )

    groups_by_div: dict[int, list[int]] = {}
    for g in groups:
        groups_by_div.setdefault(g.division_id, []).append(g.id)

    solver_reqs: list[SolverTaskRequirement] = []
    for r in reqs:
        subj = subjects_by_id[r.subject_id]
        div = divs_by_id.get(r.division_id) if r.division_id else None
        gids = json.loads(r.target_group_ids_json or "[]")
        attendance = None
        if len(gids) == 1 and gids[0] in groups_by_id and groups_by_id[gids[0]].student_count is not None:
            attendance = groups_by_id[gids[0]].student_count
        elif not gids and div is not None and div.student_count is not None:
            attendance = div.student_count

        solver_reqs.append(
            SolverTaskRequirement(
                requirement_id=r.id,
                faculty_id=r.faculty_id,
                secondary_faculty_id=r.secondary_faculty_id,
                display_faculty_code=r.display_faculty_code,
                attribution_status=r.attribution_status,
                verification_status=getattr(r, "verification_status", "CONFIRMED"),
                subject_id=r.subject_id,
                subject_name=subj.name,
                subject_short_name=subj.short_name,
                subject_kind=getattr(subj, "subject_kind", "REGULAR"),
                division_id=r.division_id,
                division_name=div.name if div else "",
                session_type=r.session_type,
                group_ids=gids,
                weekly_hours=r.weekly_hours,
                block_size=r.session_block_size,
                priority_tier=r.priority_tier,
                preferred_periods=json.loads(getattr(r, "preferred_periods_json", "[]") or "[]")
                or json.loads(getattr(subj, "preferred_periods_json", "[]") or "[]"),
                syllabus_hours=r.syllabus_hours,
                is_provisional=r.is_provisional,
                is_excluded=r.is_excluded,
                is_supplementary=bool(getattr(r, "is_supplementary", False)),
                batch_scheduling_mode=(getattr(subj, "batch_scheduling_mode", "COORDINATED") or "COORDINATED").upper(),
                attendance_count=attendance,
                notes=r.notes,
            )
        )

    baseline_sessions: list[SolverSessionSnapshot] = []
    locked_sessions: list[SolverSessionSnapshot] = []
    base_ver_obj = None
    if base_version_id is not None:
        base_ver_obj = db.query(ScheduleVersion).filter(ScheduleVersion.id == base_version_id).first()
        existing_sessions = (
            db.query(ScheduledSession)
            .filter(ScheduledSession.version_id == base_version_id)
            .all()
        )
        for es in existing_sessions:
            subj = subjects_by_id.get(es.subject_id) if es.subject_id else None
            div = divs_by_id.get(es.division_id)
            grp = groups_by_id.get(es.practical_group_id) if es.practical_group_id else None
            rm = rooms_by_id.get(es.room_id)
            snap = SolverSessionSnapshot(
                session_id=es.id,
                requirement_id=es.requirement_id,
                faculty_id=es.faculty_id,
                secondary_faculty_id=es.secondary_faculty_id,
                display_faculty_code=es.display_faculty_code,
                attribution_status=es.attribution_status,
                subject_id=es.subject_id,
                subject_name=subj.name if subj else (es.custom_label or ""),
                subject_short_name=subj.short_name if subj else (es.custom_label or ""),
                division_id=es.division_id,
                division_name=div.name if div else "",
                practical_group_id=es.practical_group_id,
                practical_group_name=grp.name if grp else None,
                room_id=es.room_id,
                room_code=rm.code if rm else "",
                day_of_week=es.day_of_week,
                start_period=es.start_period,
                duration_periods=es.duration_periods,
                session_type=es.session_type,
                is_locked=es.is_locked,
                is_provisional=es.is_provisional,
                sync_group_id=es.sync_group_id,
                split_group_id=es.split_group_id,
                split_part_index=es.split_part_index,
                custom_label=es.custom_label,
                allow_p7_slot=("[P7_AUTHORIZED]" in (es.notes or "")) or (es.session_type in ("ACTIVITY", "TRAINING", "SPECIAL")),
                notes=es.notes or "",
            )
            baseline_sessions.append(snap)
            if es.is_locked or not locked_only:
                locked_sessions.append(snap)

    eff_config = config.model_copy() if config else SolverConfig()
    thr_setting = db.query(SystemSetting).filter(SystemSetting.key == "workload_thresholds").first()
    if thr_setting and thr_setting.value_json:
        try:
            thr_data = json.loads(thr_setting.value_json)
            if config is None:
                eff_config.max_faculty_daily_hours = int(thr_data.get("max_daily_hours", 4))
                eff_config.max_faculty_weekly_hours = int(thr_data.get("max_weekly_hours", 20))
                eff_config.max_faculty_consecutive_hours = int(thr_data.get("max_consecutive_hours", 3))
        except (ValueError, TypeError):
            pass

    lab_cfg = db.query(SystemSetting).filter(SystemSetting.key == "lab_utilization_config").first()
    if lab_cfg and lab_cfg.value_json:
        try:
            ldata = json.loads(lab_cfg.value_json)
            if config is None:
                eff_config.target_lab_utilization_pct = float(ldata.get("target_utilization_pct", 50.0))
        except (ValueError, TypeError):
            pass

    policy_cfg = db.query(SystemSetting).filter(SystemSetting.key == "constraint_policy").first()
    if policy_cfg and policy_cfg.value_json and config is None:
        try:
            pdata = json.loads(policy_cfg.value_json)
            eff_config.enforce_max_2_practical_slots = bool(pdata.get("enforce_max_2_practical_slots", True))
            eff_config.enforce_min_3_lecture_mornings = bool(pdata.get("enforce_min_3_lecture_mornings", True))
            eff_config.enforce_p7_outside_syllabus = bool(pdata.get("enforce_p7_outside_syllabus", True))
            eff_config.enforce_lab_only_practical = bool(pdata.get("enforce_lab_only_practical", False))
            eff_config.enforce_classroom_only_theory = bool(pdata.get("enforce_classroom_only_theory", True))
            if isinstance(pdata.get("morning_periods"), list) and pdata["morning_periods"]:
                eff_config.morning_periods = [int(x) for x in pdata["morning_periods"]]
        except (ValueError, TypeError):
            pass

    excluded_breaks: list[dict] = []
    sched_cfg = db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first()
    if sched_cfg and sched_cfg.value_json:
        try:
            sc_data = json.loads(sched_cfg.value_json)
            if isinstance(sc_data.get("breaks"), list):
                excluded_breaks = sc_data["breaks"]
            if config is None:
                eff_config.entire_p7_locked = bool(sc_data.get("p7_config", {}).get("entire_p7_locked", False))
                p7_cfg_dur = sc_data.get("p7_config", {}).get("duration_minutes")
                if p7_cfg_dur is not None:
                    eff_config.p7_duration_minutes = int(p7_cfg_dur)
        except (ValueError, TypeError):
            pass

    p7_slot_durs = [ts.duration_minutes for ts in time_slots if ts.period_no == 7]
    if p7_slot_durs and config is None:
        eff_config.p7_duration_minutes = int(p7_slot_durs[0])

    if base_ver_obj is not None and config is None:
        if base_ver_obj.version_type in ("MANUAL", "IMPORTED"):
            eff_config.allow_partial_draft = True
            # Manual builder enforces over-allocation via explicit confirm_over_allocation prompt, then warns YELLOW
            eff_config.enforce_excess_hours_as_hard = False
        if base_ver_obj.version_type == "IMPORTED":
            # Handmade imports preserve deliberate manual structure & emit soft warnings instead of rejecting
            eff_config.enforce_p7_outside_syllabus = False
            eff_config.enforce_lab_only_practical = False
            eff_config.enforce_max_2_practical_slots = False
            eff_config.enforce_min_3_lecture_mornings = False

    blocked_room_slots_set: set[tuple[int, int, int]] = set()
    room_avail_cfg = db.query(SystemSetting).filter(SystemSetting.key == "room_availability_config").first()
    if room_avail_cfg and room_avail_cfg.value_json:
        try:
            avail_map = json.loads(room_avail_cfg.value_json)
            if isinstance(avail_map, dict):
                for rid_str, entries in avail_map.items():
                    try:
                        rid_int = int(rid_str)
                    except (TypeError, ValueError):
                        continue
                    if not isinstance(entries, list):
                        continue
                    for item in entries:
                        if isinstance(item, dict) and item.get("day_of_week") is not None and item.get("period_no") is not None:
                            blocked_room_slots_set.add((rid_int, int(item["day_of_week"]), int(item["period_no"])))
        except (ValueError, TypeError):
            pass

    return SolverInput(
        term_name=term.name,
        rooms=[
            SolverRoom(
                id=r.id,
                code=r.code,
                room_type=r.room_type,
                name=r.name,
                capacity=r.capacity,
                floor=r.floor,
                active=r.active,
            )
            for r in rooms
        ],
        blocked_room_slots=sorted(blocked_room_slots_set),
        divisions=[
            SolverDivision(
                id=d.id,
                name=d.name,
                year_level=d.year_level,
                home_classroom_id=d.home_classroom_id,
                home_room_code=rooms_by_id[d.home_classroom_id].code if d.home_classroom_id in rooms_by_id else "",
                group_ids=groups_by_div.get(d.id, []),
                student_count=d.student_count,
            )
            for d in divisions
        ],
        working_periods=[
            SolverWorkingPeriod(
                day_of_week=ts.day_of_week,
                period_no=ts.period_no,
                start_time=ts.start_time,
                end_time=ts.end_time,
                duration_minutes=ts.duration_minutes,
                slot_category=ts.slot_category,
                is_schedulable=ts.is_schedulable,
            )
            for ts in time_slots
        ],
        excluded_breaks=excluded_breaks,
        groups=[
            SolverGroup(
                id=g.id,
                division_id=g.division_id,
                name=g.name,
                group_type=g.group_type,
                subject_id=g.subject_id,
                student_count=g.student_count,
            )
            for g in groups
        ],
        faculty=[
            SolverFaculty(
                id=f.id,
                code=f.code,
                full_name=f.full_name,
                project_seminar_hours=f.project_seminar_hours,
                max_weekly_hours=f.max_weekly_hours,
                max_daily_hours=f.max_daily_hours,
                max_consecutive_hours=f.max_consecutive_hours,
                color_hex=f.color_hex,
                reported_teaching_hours=f.reported_teaching_hours,
                commitments=comm_by_fac.get(f.id, []),
            )
            for f in faculty_list
        ],
        room_preferences=[
            SolverRoomPreference(
                subject_id=p.subject_id,
                room_id=p.room_id,
                priority_rank=p.priority_rank,
                is_required=p.is_required,
            )
            for p in prefs
            if p.subject_id is not None
        ],
        requirements=solver_reqs,
        locked_sessions=locked_sessions if locked_only else [],
        baseline_sessions=baseline_sessions,
        config=eff_config,
    )


def _persist_solver_output_as_version(
    db: Session,
    term_id: int,
    name: str,
    output: SolverOutput,
    *,
    created_by: str,
    actor_role: str,
    publish: bool,
    audit_action: str = "GENERATE_TIMETABLE",
    version_type: str = "STANDARD",
    parent_version_id: int | None = None,
    status_override: str | None = None,
) -> ScheduleVersion:
    max_ver = db.query(ScheduleVersion).filter(ScheduleVersion.term_id == term_id).count()
    if publish and status_override != "EXPERIMENTAL":
        db.query(ScheduleVersion).filter(
            ScheduleVersion.term_id == term_id,
            ScheduleVersion.status == "PUBLISHED",
        ).update({"status": "ARCHIVED"})

    ver_status = status_override or ("PUBLISHED" if publish else "DRAFT")
    version = ScheduleVersion(
        term_id=term_id,
        version_number=max_ver + 1,
        name=name,
        status=ver_status,
        version_type=version_type,
        parent_version_id=parent_version_id,
        solver_status=output.status,
        objective_score=output.objective_score,
        solve_time_ms=output.solve_time_ms,
        total_required_hours=output.total_required_hours,
        total_scheduled_hours=output.total_scheduled_hours,
        total_unscheduled_hours=output.total_unscheduled_hours,
        hard_conflicts_count=len(output.cross_check.hard_conflicts),
        validation_summary_json=json.dumps(
            {
                "cross_check": output.cross_check.model_dump(),
                "occupancy": output.occupancy.model_dump(),
                "weekly_summary": [w.model_dump() for w in output.weekly_summary],
                "diff_from_baseline": [d.model_dump() for d in output.diff_from_baseline],
            }
        ),
        created_by=created_by,
    )
    db.add(version)
    db.flush()

    for s in output.sessions:
        db.add(
            ScheduledSession(
                version_id=version.id,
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

    for u in output.unscheduled:
        db.add(
            UnscheduledRequirement(
                version_id=version.id,
                requirement_id=u.requirement_id,
                division_name=u.division_name,
                subject_name=u.subject_name,
                faculty_display=u.faculty_display,
                session_type=u.session_type,
                target_group_labels=u.target_group_labels,
                required_hours=u.required_hours,
                scheduled_hours=u.scheduled_hours,
                remaining_hours=u.remaining_hours,
                status=u.status,
                reason=u.reason,
            )
        )

    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=created_by,
            actor_role=actor_role,
            action=audit_action,
            entity_type="ScheduleVersion",
            entity_id=str(version.id),
            details_json=json.dumps(
                {
                    "version_number": version.version_number,
                    "solver_status": output.status,
                    "scheduled_hours": output.total_scheduled_hours,
                    "unscheduled_hours": output.total_unscheduled_hours,
                    "hard_conflicts": len(output.cross_check.hard_conflicts),
                }
            ),
        )
    )
    db.commit()
    db.refresh(version)
    return version


def generate_and_persist_schedule(
    db: Session,
    term_id: int,
    name: str,
    created_by: str = "admin",
    actor_role: str = "ADMIN",
    base_version_id: int | None = None,
    publish: bool = False,
    config: SolverConfig | None = None,
) -> tuple[ScheduleVersion, SolverOutput]:
    """Run decoupled solver and store a new versioned master timetable atomically."""
    solver_input = build_solver_input_from_db(
        db=db,
        term_id=term_id,
        base_version_id=base_version_id,
        locked_only=True,
        config=config,
    )
    output = solve_timetable(solver_input)
    version = _persist_solver_output_as_version(
        db=db,
        term_id=term_id,
        name=name,
        output=output,
        created_by=created_by,
        actor_role=actor_role,
        publish=publish,
    )
    return version, output


def generate_scoped_preview(
    db: Session,
    version_id: int,
    *,
    scope: str,
    name: str = "",
    target_division_id: int | None = None,
    filter_division_id: int | None = None,
    filter_day_of_week: int | None = None,
    filter_faculty_id: int | None = None,
    filter_room_id: int | None = None,
    allow_cross_class_resolution: bool = True,
    created_by: str = "coordinator",
    actor_role: str = "COORDINATOR",
    config: SolverConfig | None = None,
) -> dict:
    """Preview GLOBAL, CLASS, or AREA regeneration without altering the active version until confirmed."""
    base_ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    full_input = build_solver_input_from_db(
        db=db,
        term_id=base_ver.term_id,
        base_version_id=version_id,
        locked_only=False,
        config=config,
    )
    baseline = full_input.baseline_sessions
    user_locked = [s for s in baseline if s.is_locked]

    if scope == "GLOBAL":
        target_ids = {s.session_id for s in baseline if not s.is_locked and s.session_id is not None}
    elif scope == "CLASS":
        target_ids = {
            s.session_id
            for s in baseline
            if not s.is_locked and s.division_id == target_division_id and s.session_id is not None
        }
    else:  # AREA
        target_ids = set()
        for s in baseline:
            if s.is_locked or s.session_id is None:
                continue
            if filter_division_id is not None and s.division_id != filter_division_id:
                continue
            if filter_day_of_week is not None and s.day_of_week != filter_day_of_week:
                continue
            if filter_faculty_id is not None and s.faculty_id != filter_faculty_id and s.secondary_faculty_id != filter_faculty_id:
                continue
            if filter_room_id is not None and s.room_id != filter_room_id:
                continue
            target_ids.add(s.session_id)

    outside_unlocked = [s for s in baseline if not s.is_locked and s.session_id not in target_ids]
    frozen_divs: list[int] = []
    if scope == "CLASS" and target_division_id is not None:
        frozen_divs = [d.id for d in full_input.divisions if d.id != target_division_id]
    elif scope == "AREA" and filter_division_id is not None:
        frozen_divs = [d.id for d in full_input.divisions if d.id != filter_division_id]

    # Stage 1: strictly lock unrelated classes / outside areas alongside all user locks
    stage1_input = full_input.model_copy(
        update={
            "locked_sessions": user_locked + outside_unlocked,
            "soft_pinned_sessions": [],
            "frozen_division_ids": frozen_divs,
        }
    )
    output = solve_timetable(stage1_input)
    used_cross_class_relaxation = False

    if (
        (output.status == "INFEASIBLE" or not output.cross_check.passed)
        and scope in ("CLASS", "AREA")
        and allow_cross_class_resolution
    ):
        # Stage 2: relax only unlocked sessions outside target scope with heavy preservation penalty
        stage2_input = full_input.model_copy(
            update={
                "locked_sessions": user_locked,
                "soft_pinned_sessions": outside_unlocked,
            }
        )
        stage2_out = solve_timetable(stage2_input)
        if stage2_out.status != "INFEASIBLE":
            output = stage2_out
            used_cross_class_relaxation = True

    if output.status == "INFEASIBLE" or not output.cross_check.passed:
        return {
            "feasible": False,
            "scope": scope,
            "candidate_version_id": None,
            "locked_unchanged_count": len(user_locked),
            "used_cross_class_relaxation": used_cross_class_relaxation,
            "conflicts": output.cross_check.hard_conflicts or ["Locked sessions or commitments prevent a feasible schedule."],
            "diff_from_baseline": [],
            "cross_class_changes": [],
            "cross_check": output.cross_check.model_dump(),
        }

    cand_name = name.strip() or f"{scope} Regeneration Preview (from v{base_ver.version_number})"
    cand_ver = _persist_solver_output_as_version(
        db=db,
        term_id=base_ver.term_id,
        name=cand_name,
        output=output,
        created_by=created_by,
        actor_role=actor_role,
        publish=False,
        audit_action=f"PREVIEW_{scope}_REGEN",
    )

    target_div_names = (
        {d.name for d in full_input.divisions if d.id == target_division_id}
        if scope == "CLASS" and target_division_id is not None
        else set()
    )
    cross_class_changes = [
        d.model_dump()
        for d in output.diff_from_baseline
        if target_div_names and d.division_name not in target_div_names
    ]

    return {
        "feasible": True,
        "scope": scope,
        "base_version_id": base_ver.id,
        "candidate_version_id": cand_ver.id,
        "candidate_version_number": cand_ver.version_number,
        "solver_status": output.status,
        "solve_time_ms": output.solve_time_ms,
        "locked_unchanged_count": len(user_locked),
        "used_cross_class_relaxation": used_cross_class_relaxation,
        "diff_from_baseline": [d.model_dump() for d in output.diff_from_baseline],
        "cross_class_changes": cross_class_changes,
        "unscheduled": [u.model_dump() for u in output.unscheduled],
        "cross_check": output.cross_check.model_dump(),
        "weekly_summary": [w.model_dump() for w in output.weekly_summary],
    }


def compute_version_impact(db: Session, from_version_id: int, to_version_id: int) -> dict:
    """Compute comprehensive block, faculty, class, and laboratory utilization delta between two versions."""
    from fastapi import HTTPException
    from app.engine.solver import _compute_diff
    from app.engine.validator import compute_occupancy_metrics

    v1 = db.query(ScheduleVersion).filter(ScheduleVersion.id == from_version_id).first()
    v2 = db.query(ScheduleVersion).filter(ScheduleVersion.id == to_version_id).first()
    if not v1 or not v2:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    in1 = build_solver_input_from_db(db=db, term_id=v1.term_id, base_version_id=v1.id, locked_only=False)
    in2 = build_solver_input_from_db(db=db, term_id=v2.term_id, base_version_id=v2.id, locked_only=False)
    diff = _compute_diff(in1.baseline_sessions, in2.baseline_sessions)

    occ1 = compute_occupancy_metrics(in1, in1.baseline_sessions)
    occ2 = compute_occupancy_metrics(in2, in2.baseline_sessions)
    lu1 = occ1.lab_utilization
    lu2 = occ2.lab_utilization

    changed = [d for d in diff if d.change_type != "UNCHANGED"]
    unchanged = [d for d in diff if d.change_type == "UNCHANGED"]
    affected_classes = sorted({d.division_name for d in changed})

    lab_changes = 0
    fac_changes = 0
    # Match paired session keys for faculty/lab diffs
    by_key1: dict[tuple, list] = {}
    by_key2: dict[tuple, list] = {}
    for s in in1.baseline_sessions:
        by_key1.setdefault((s.division_name, s.subject_name, s.practical_group_name or ""), []).append(s)
    for s in in2.baseline_sessions:
        by_key2.setdefault((s.division_name, s.subject_name, s.practical_group_name or ""), []).append(s)
    for k, lst1 in by_key1.items():
        lst2 = by_key2.get(k, [])
        for a, b in zip(sorted(lst1, key=lambda x: (x.day_of_week, x.start_period)), sorted(lst2, key=lambda x: (x.day_of_week, x.start_period))):
            if a.room_code != b.room_code:
                lab_changes += 1
            if a.display_faculty_code != b.display_faculty_code:
                fac_changes += 1

    per_lab_delta = []
    if lu1 and lu2:
        m1 = {l.room_code: l for l in lu1.labs}
        for l2 in lu2.labs:
            l1 = m1.get(l2.room_code)
            per_lab_delta.append(
                {
                    "room_code": l2.room_code,
                    "from_pct": l1.utilization_pct if l1 else 0.0,
                    "to_pct": l2.utilization_pct,
                    "delta_pct": round(l2.utilization_pct - (l1.utilization_pct if l1 else 0.0), 1),
                    "from_hours": l1.occupied_hours if l1 else 0,
                    "to_hours": l2.occupied_hours,
                }
            )

    return {
        "from_version": {"id": v1.id, "version_number": v1.version_number, "name": v1.name, "status": v1.status, "version_type": v1.version_type},
        "to_version": {"id": v2.id, "version_number": v2.version_number, "name": v2.name, "status": v2.status, "version_type": v2.version_type},
        "changed_count": len(changed),
        "unchanged_count": len(unchanged),
        "locked_count": sum(1 for s in in2.baseline_sessions if s.is_locked),
        "affected_classes": affected_classes,
        "lab_changes_count": lab_changes,
        "faculty_changes_count": fac_changes,
        "utilization_diff": {
            "from_overall_pct": lu1.overall_utilization_pct if lu1 else 0.0,
            "to_overall_pct": lu2.overall_utilization_pct if lu2 else 0.0,
            "delta_pct": round((lu2.overall_utilization_pct if lu2 else 0.0) - (lu1.overall_utilization_pct if lu1 else 0.0), 1),
            "target_pct": lu2.target_utilization_pct if lu2 else 50.0,
            "max_feasible_pct": lu2.max_feasible_utilization_pct if lu2 else 0.0,
            "per_lab": per_lab_delta,
        },
        "diff": [d.model_dump() for d in diff],
    }


def generate_advanced_test_version(
    db: Session,
    term_id: int,
    *,
    base_version_id: int | None,
    mode: str = "OVERWRITE",
    name: str = "",
    optimize_lab_utilization: bool = True,
    target_lab_utilization_pct: float = 50.0,
    balance_faculty_workload: bool = True,
    minimize_changes: bool = False,
    random_seed: int = 101,
    max_time_seconds: int = 30,
    created_by: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> dict:
    """Run Advanced Test Mode experimental optimization safely without overwriting approved timetable."""
    from fastapi import HTTPException

    if base_version_id is None:
        base_ver = (
            db.query(ScheduleVersion)
            .filter(ScheduleVersion.term_id == term_id, ScheduleVersion.status == "PUBLISHED")
            .order_by(ScheduleVersion.version_number.desc())
            .first()
        )
    else:
        base_ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == base_version_id).first()
    if not base_ver:
        raise HTTPException(status_code=404, detail="Baseline ScheduleVersion not found")

    cfg = SolverConfig(
        random_seed=random_seed,
        max_time_seconds=max_time_seconds,
        perturbation_penalty=8_000 if minimize_changes else 0,
        optimize_lab_utilization=optimize_lab_utilization,
        target_lab_utilization_pct=target_lab_utilization_pct,
        balance_faculty_workload=balance_faculty_workload,
    )
    solver_input = build_solver_input_from_db(
        db=db,
        term_id=term_id,
        base_version_id=base_ver.id,
        locked_only=True,
        config=cfg,
    )
    output = solve_timetable(solver_input)
    if output.status == "INFEASIBLE":
        return {
            "feasible": False,
            "test_version_id": None,
            "conflicts": output.cross_check.hard_conflicts or ["Locked sessions prevent generating an experimental reorganization."],
            "cross_check": output.cross_check.model_dump(),
        }

    test_label = name.strip() or f"Advanced Test ({mode} · from v{base_ver.version_number})"
    test_ver = _persist_solver_output_as_version(
        db=db,
        term_id=term_id,
        name=test_label,
        output=output,
        created_by=created_by,
        actor_role=actor_role,
        publish=False,
        audit_action="ADVANCED_TEST_GENERATE",
        version_type="EXPERIMENTAL",
        parent_version_id=base_ver.id,
        status_override="EXPERIMENTAL",
    )
    impact = compute_version_impact(db, base_ver.id, test_ver.id)
    return {
        "feasible": True,
        "test_version_id": test_ver.id,
        "test_version_number": test_ver.version_number,
        "parent_version_id": base_ver.id,
        "solver_status": output.status,
        "solve_time_ms": output.solve_time_ms,
        "cross_check": output.cross_check.model_dump(),
        "impact": impact,
    }


def apply_experimental_version(
    db: Session,
    test_version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    """Validate and promote an Experimental Test timetable cleanly to Published Standard, preserving prior version."""
    from fastapi import HTTPException
    from app.engine.validator import compute_unscheduled_items, validate_schedule

    test_ver = db.query(ScheduleVersion).filter(ScheduleVersion.id == test_version_id).first()
    if not test_ver:
        raise HTTPException(status_code=404, detail="Experimental ScheduleVersion not found")

    solver_input = build_solver_input_from_db(
        db=db, term_id=test_ver.term_id, base_version_id=test_ver.id, locked_only=False
    )
    unsched = compute_unscheduled_items(solver_input, solver_input.baseline_sessions)
    report = validate_schedule(solver_input, solver_input.baseline_sessions, unsched)
    if not report.passed:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Experimental timetable failed hard constraint validation and cannot replace approved schedule.",
                "conflicts": report.hard_conflicts,
            },
        )

    prev_pub = (
        db.query(ScheduleVersion)
        .filter(ScheduleVersion.term_id == test_ver.term_id, ScheduleVersion.status == "PUBLISHED")
        .order_by(ScheduleVersion.version_number.desc())
        .first()
    )
    if prev_pub:
        prev_pub.status = "ARCHIVED"

    max_ver = db.query(ScheduleVersion).filter(ScheduleVersion.term_id == test_ver.term_id).count()
    approved = ScheduleVersion(
        term_id=test_ver.term_id,
        version_number=max_ver + 1,
        name=f"Approved Timetable (from Test v{test_ver.version_number})",
        status="PUBLISHED",
        version_type="STANDARD",
        parent_version_id=prev_pub.id if prev_pub else test_ver.parent_version_id,
        solver_status=test_ver.solver_status,
        objective_score=test_ver.objective_score,
        solve_time_ms=test_ver.solve_time_ms,
        total_required_hours=test_ver.total_required_hours,
        total_scheduled_hours=test_ver.total_scheduled_hours,
        total_unscheduled_hours=test_ver.total_unscheduled_hours,
        hard_conflicts_count=len(report.hard_conflicts),
        validation_summary_json=test_ver.validation_summary_json,
        created_by=actor_username,
    )
    db.add(approved)
    db.flush()

    for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == test_ver.id).all():
        db.add(
            ScheduledSession(
                version_id=approved.id,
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
    for u in db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id == test_ver.id).all():
        db.add(
            UnscheduledRequirement(
                version_id=approved.id,
                requirement_id=u.requirement_id,
                division_name=u.division_name,
                subject_name=u.subject_name,
                faculty_display=u.faculty_display,
                session_type=u.session_type,
                target_group_labels=u.target_group_labels,
                required_hours=u.required_hours,
                scheduled_hours=u.scheduled_hours,
                remaining_hours=u.remaining_hours,
                status=u.status,
                reason=u.reason,
            )
        )
    test_ver.status = "ARCHIVED"
    db.add(
        AuditLog(
            term_id=approved.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="APPLY_EXPERIMENTAL_TIMETABLE",
            entity_type="ScheduleVersion",
            entity_id=str(approved.id),
            details_json=json.dumps(
                {
                    "from_test_version": test_ver.id,
                    "previous_published": prev_pub.id if prev_pub else None,
                }
            ),
        )
    )
    db.commit()
    db.refresh(approved)
    return approved


def restore_schedule_version(
    db: Session,
    target_version_id: int,
    *,
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
) -> ScheduleVersion:
    """Restore a previously saved standard schedule version cleanly to PUBLISHED."""
    from fastapi import HTTPException
    from app.engine.validator import compute_unscheduled_items, validate_schedule

    target = db.query(ScheduleVersion).filter(ScheduleVersion.id == target_version_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target ScheduleVersion not found")

    solver_input = build_solver_input_from_db(
        db=db, term_id=target.term_id, base_version_id=target.id, locked_only=False
    )
    unsched = compute_unscheduled_items(solver_input, solver_input.baseline_sessions)
    report = validate_schedule(solver_input, solver_input.baseline_sessions, unsched)
    if not report.passed:
        raise HTTPException(
            status_code=409,
            detail={"message": "Version cannot be restored because it fails hard constraint validation.", "conflicts": report.hard_conflicts},
        )

    db.query(ScheduleVersion).filter(
        ScheduleVersion.term_id == target.term_id, ScheduleVersion.status == "PUBLISHED"
    ).update({"status": "ARCHIVED"})
    target.status = "PUBLISHED"
    target.version_type = "STANDARD"
    db.add(
        AuditLog(
            term_id=target.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="RESTORE_VERSION",
            entity_type="ScheduleVersion",
            entity_id=str(target.id),
            details_json=json.dumps({"version_number": target.version_number, "name": target.name}),
        )
    )
    db.commit()
    db.refresh(target)
    return target
