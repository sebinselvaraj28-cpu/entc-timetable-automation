"""Four-metric occupancy calculator, 7-way cross-checker, and hard-conflict validator."""
from __future__ import annotations

from collections import defaultdict
import json
import re

from app.engine.contracts import (
    CrossCheckReport,
    DivisionMetric,
    DivisionWeeklySummary,
    FacultyMetric,
    GroupMetric,
    LabSlotHeatCell,
    LabUtilizationRoom,
    LabUtilizationSummary,
    MoveValidationResult,
    OccupancyMetricsSummary,
    RoomCellSessionDetail,
    RoomDayUtilization,
    RoomMetric,
    RoomSlotHeatCell,
    RoomUtilizationRoom,
    RoomUtilizationSummary,
    SolverInput,
    SolverSessionSnapshot,
    SolverUnscheduledItem,
    SolverWorkingPeriod,
    ValidationNotification,
)

DAY_SHORT_NAMES = ["MON", "TUE", "WED", "THU", "FRI"]
DAY_FULL_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def _prac_unit_key(s: SolverSessionSnapshot) -> tuple:
    """Group coordinated batch blocks or split 1+1 segments into logical practical slots."""
    if s.sync_group_id:
        return ("SYNC", s.sync_group_id)
    if s.split_group_id:
        return ("SPLIT", s.split_group_id)
    return ("BLOCK", s.start_period)


def compute_unscheduled_items(
    solver_input: SolverInput,
    sessions: list[SolverSessionSnapshot],
) -> list[SolverUnscheduledItem]:
    """Compute any unscheduled requirement hours dynamically from a sessions list."""
    groups_by_id = {g.id: g for g in solver_input.groups}
    sched_hours_by_req: dict[int, int] = defaultdict(int)
    for s in sessions:
        if s.requirement_id is not None:
            sched_hours_by_req[s.requirement_id] += s.duration_periods

    unscheduled: list[SolverUnscheduledItem] = []
    for req in solver_input.requirements:
        if req.is_excluded or getattr(req, "is_supplementary", False) or req.division_id is None:
            continue
        expected = req.weekly_hours * max(1, len(req.group_ids))
        sched = sched_hours_by_req[req.requirement_id]
        rem = expected - sched
        if rem > 0:
            labels = (
                ",".join(groups_by_id[g].name for g in req.group_ids if g in groups_by_id)
                if req.group_ids
                else "ALL"
            )
            unscheduled.append(
                SolverUnscheduledItem(
                    requirement_id=req.requirement_id,
                    division_name=req.division_name,
                    subject_name=req.subject_name,
                    faculty_display=req.display_faculty_code,
                    session_type=req.session_type,
                    target_group_labels=labels,
                    required_hours=expected,
                    scheduled_hours=sched,
                    remaining_hours=rem,
                    status="UNSCHEDULED" if sched == 0 else "PARTIALLY SCHEDULED",
                    reason=(
                        f"{req.division_name} regular P1-P6 capacity is 30h/week while total requirement exceeds 30 slots "
                        f"or hours were unallocated."
                    ),
                )
            )
    return unscheduled


def _covered_periods(session: SolverSessionSnapshot) -> list[int]:
    return [session.start_period + offset for offset in range(session.duration_periods)]


def compute_occupancy_metrics(
    solver_input: SolverInput,
    sessions: list[SolverSessionSnapshot],
) -> OccupancyMetricsSummary:
    """Compute Faculty Workload, Division Occupancy, Group Occupancy, and Room Occupancy separately."""
    faculty_sched_hours: dict[int, int] = defaultdict(int)
    faculty_slots: dict[int, set[tuple[int, int]]] = defaultdict(set)
    div_slots: dict[int, set[tuple[int, int]]] = defaultdict(set)
    div_theory_slots: dict[int, set[tuple[int, int]]] = defaultdict(set)
    div_prac_slots: dict[int, set[tuple[int, int]]] = defaultdict(set)
    group_sched_hours: dict[int, int] = defaultdict(int)
    room_sched_hours: dict[int, int] = defaultdict(int)

    for s in sessions:
        periods = _covered_periods(s)
        dur = len(periods)
        if s.faculty_id is not None:
            faculty_sched_hours[s.faculty_id] += dur
            for p in periods:
                faculty_slots[s.faculty_id].add((s.day_of_week, p))
        if s.secondary_faculty_id is not None:
            for p in periods:
                faculty_slots[s.secondary_faculty_id].add((s.day_of_week, p))

        for p in periods:
            div_slots[s.division_id].add((s.day_of_week, p))
            if s.practical_group_id is None:
                div_theory_slots[s.division_id].add((s.day_of_week, p))
            else:
                div_prac_slots[s.division_id].add((s.day_of_week, p))

        if s.practical_group_id is not None:
            group_sched_hours[s.practical_group_id] += dur

        room_sched_hours[s.room_id] += dur

    # Required hours by faculty, division, and group
    faculty_req_hours: dict[int, int] = defaultdict(int)
    group_req_hours: dict[int, int] = defaultdict(int)
    div_theory_req: dict[int, int] = defaultdict(int)
    div_group_req_by_div: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))

    for req in solver_input.requirements:
        if req.is_excluded or getattr(req, "is_supplementary", False) or req.division_id is None:
            continue
        if req.group_ids:
            if req.faculty_id is not None:
                faculty_req_hours[req.faculty_id] += req.weekly_hours * len(req.group_ids)
            for gid in req.group_ids:
                group_req_hours[gid] += req.weekly_hours
                div_group_req_by_div[req.division_id][gid] += req.weekly_hours
        else:
            if req.faculty_id is not None:
                faculty_req_hours[req.faculty_id] += req.weekly_hours
            div_theory_req[req.division_id] += req.weekly_hours

    faculty_metrics: list[FacultyMetric] = []
    for fac in solver_input.faculty:
        ext_hours = sum(
            c.weekly_hours
            for c in fac.commitments
            if c.commitment_type == "EXTERNAL_HOURS"
        )
        sched_teach = faculty_sched_hours[fac.id]
        faculty_metrics.append(
            FacultyMetric(
                faculty_id=fac.id,
                code=fac.code,
                full_name=fac.full_name,
                scheduled_teaching_hours=sched_teach,
                required_teaching_hours=faculty_req_hours[fac.id],
                slot_occupancy_hours=len(faculty_slots[fac.id]),
                project_seminar_hours=fac.project_seminar_hours,
                external_reserved_hours=ext_hours,
                total_workload_hours=sched_teach + fac.project_seminar_hours + ext_hours,
                reported_teaching_hours=fac.reported_teaching_hours,
            )
        )

    groups_by_div: dict[int, list] = defaultdict(list)
    for g in solver_input.groups:
        groups_by_div[g.division_id].append(g)

    div_metrics: list[DivisionMetric] = []
    div_map = {d.id: d for d in solver_input.divisions}
    for div in solver_input.divisions:
        div_groups = groups_by_div[div.id]
        # For fixed-batch divisions (SE/TE), parallel practical division hours equal max batch hours
        # For BE operational groups (each subject has its own operational group), sequential sum is expected occupancy
        has_op_groups = any(g.group_type == "OPERATIONAL_GROUP" for g in div_groups)
        if has_op_groups:
            prac_req = sum(div_group_req_by_div[div.id].values())
        elif div_group_req_by_div[div.id]:
            prac_req = max(div_group_req_by_div[div.id].values())
        else:
            prac_req = 0

        req_div_total = div_theory_req[div.id] + prac_req
        sched_div_total = len(div_slots[div.id])
        unsched = max(0, req_div_total - sched_div_total)
        status = "COMPLETE" if unsched == 0 else "PARTIALLY SCHEDULED"
        div_metrics.append(
            DivisionMetric(
                division_id=div.id,
                division_name=div.name,
                required_hours=req_div_total,
                scheduled_hours=sched_div_total,
                unscheduled_hours=unsched,
                theory_hours=len(div_theory_slots[div.id]),
                practical_occupancy_hours=len(div_prac_slots[div.id]),
                status=status,
            )
        )

    group_metrics: list[GroupMetric] = []
    for g in solver_input.groups:
        dname = div_map[g.division_id].name if g.division_id in div_map else ""
        group_metrics.append(
            GroupMetric(
                group_id=g.id,
                division_name=dname,
                group_name=g.name,
                group_type=g.group_type,
                required_hours=group_req_hours[g.id],
                scheduled_hours=group_sched_hours[g.id],
            )
        )

    room_metrics: list[RoomMetric] = []
    lab_slot_session: dict[tuple[int, int, int], SolverSessionSnapshot] = {}
    for s in sessions:
        for p in _covered_periods(s):
            lab_slot_session[(s.room_id, s.day_of_week, p)] = s

    lab_rooms: list[LabUtilizationRoom] = []
    for room in solver_input.rooms:
        sh = room_sched_hours[room.id]
        room_metrics.append(
            RoomMetric(
                room_id=room.id,
                room_code=room.code,
                room_type=room.room_type,
                scheduled_hours=sh,
                available_hours=30,
                utilization_pct=round((sh / 30.0) * 100.0, 1),
            )
        )
        if room.room_type == "LAB":
            heatmap: list[LabSlotHeatCell] = []
            daily_occ: dict[str, int] = {}
            daily_pct: dict[str, float] = {}
            occ_count = 0
            for d_idx, d_name in enumerate(DAY_SHORT_NAMES):
                d_hits = 0
                for p_no in range(1, 7):
                    hit = lab_slot_session.get((room.id, d_idx, p_no))
                    if hit is not None:
                        d_hits += 1
                        occ_count += 1
                        heatmap.append(
                            LabSlotHeatCell(
                                day_of_week=d_idx,
                                day_name=d_name,
                                period_no=p_no,
                                occupied=True,
                                division_name=hit.division_name,
                                group_name=hit.practical_group_name or "",
                                subject_short_name=hit.subject_short_name,
                                faculty_code=hit.display_faculty_code,
                            )
                        )
                    else:
                        heatmap.append(
                            LabSlotHeatCell(
                                day_of_week=d_idx,
                                day_name=d_name,
                                period_no=p_no,
                                occupied=False,
                            )
                        )
                daily_occ[d_name] = d_hits
                daily_pct[d_name] = round((d_hits / 6.0) * 100.0, 1)

            lab_rooms.append(
                LabUtilizationRoom(
                    room_id=room.id,
                    room_code=room.code,
                    room_name=room.code,
                    occupied_hours=occ_count,
                    available_hours=30,
                    unused_hours=max(0, 30 - occ_count),
                    utilization_pct=round((occ_count / 30.0) * 100.0, 1),
                    daily_occupied_hours=daily_occ,
                    daily_utilization_pct=daily_pct,
                    heatmap=heatmap,
                )
            )

    total_req_prac_hours = sum(
        req.weekly_hours * max(1, len(req.group_ids))
        for req in solver_input.requirements
        if not req.is_excluded and req.division_id is not None and req.session_type == "PRACTICAL"
    )
    total_lab_avail = len(lab_rooms) * 30
    total_lab_occ = sum(lr.occupied_hours for lr in lab_rooms)
    overall_lab_pct = round((total_lab_occ / total_lab_avail) * 100.0, 1) if total_lab_avail > 0 else 0.0
    max_feasible_pct = (
        round((min(total_lab_avail, total_req_prac_hours) / total_lab_avail) * 100.0, 1)
        if total_lab_avail > 0
        else 0.0
    )
    target_pct = float(solver_input.config.target_lab_utilization_pct)
    target_met = overall_lab_pct >= target_pct
    if max_feasible_pct < target_pct:
        advisory = (
            f"Approved practical workload ({total_req_prac_hours}h across {len(lab_rooms)} labs = {total_lab_avail}h capacity) "
            f"caps maximum feasible utilization at {max_feasible_pct}% without inventing extra sessions."
        )
    elif not target_met:
        advisory = f"Current utilization ({overall_lab_pct}%) is below {target_pct}% target; run optimization to increase utilization."
    else:
        advisory = f"Target utilization achieved ({overall_lab_pct}% >= {target_pct}%)."

    lab_util = LabUtilizationSummary(
        target_utilization_pct=target_pct,
        working_hours_per_day=6,
        total_available_hours=total_lab_avail,
        occupied_hours=total_lab_occ,
        unused_hours=max(0, total_lab_avail - total_lab_occ),
        overall_utilization_pct=overall_lab_pct,
        max_feasible_utilization_pct=max_feasible_pct,
        target_achieved=target_met,
        advisory_note=advisory,
        labs=lab_rooms,
    )

    room_util = compute_room_utilization(
        solver_input,
        sessions,
    )

    return OccupancyMetricsSummary(
        faculty_metrics=faculty_metrics,
        division_metrics=div_metrics,
        group_metrics=group_metrics,
        room_metrics=room_metrics,
        lab_utilization=lab_util,
        room_utilization=room_util,
    )


def _is_break_or_outside_slot(wp: SolverWorkingPeriod) -> bool:
    """Exclude breaks, lunch/recess slots, and zero/out-of-bounds periods from academic availability."""
    if wp.day_of_week < 0 or wp.day_of_week > 4 or wp.period_no < 1 or wp.duration_minutes <= 0:
        return True
    cat = (wp.slot_category or "").upper()
    return any(tok in cat for tok in ("BREAK", "LUNCH", "RECESS"))


def _is_academic_session(s: SolverSessionSnapshot) -> bool:
    """Return True for curriculum/teaching sessions; False for non-academic placeholder P7 activities."""
    return (s.subject_id is not None) or (s.faculty_id is not None) or (s.session_type != "ACTIVITY")


def _extract_p7_override_minutes(notes: str) -> int | None:
    if not notes or "[P7_AUTHORIZED]" not in notes:
        return None
    idx = notes.find("{")
    if idx < 0:
        return None
    try:
        data = json.loads(notes[idx:])
        val = data.get("duration_minutes")
        if val is not None and int(val) > 0:
            return int(val)
    except (ValueError, TypeError):
        return None
    return None


def _resolve_working_slot_map(solver_input: SolverInput) -> tuple[dict[tuple[int, int], SolverWorkingPeriod], int]:
    slot_map: dict[tuple[int, int], SolverWorkingPeriod] = {}
    if solver_input.working_periods:
        for wp in solver_input.working_periods:
            if not _is_break_or_outside_slot(wp):
                slot_map[(wp.day_of_week, wp.period_no)] = wp
    else:
        p7_mins = int(getattr(solver_input.config, "p7_duration_minutes", 45) or 45)
        for d in range(5):
            for p in range(1, 7):
                slot_map[(d, p)] = SolverWorkingPeriod(
                    day_of_week=d,
                    period_no=p,
                    duration_minutes=60,
                    slot_category="REGULAR",
                    is_schedulable=True,
                )
            if p7_mins > 0:
                slot_map[(d, 7)] = SolverWorkingPeriod(
                    day_of_week=d,
                    period_no=7,
                    duration_minutes=p7_mins,
                    slot_category="P7_SPECIAL",
                    is_schedulable=False,
                )
    p7_durs = [wp.duration_minutes for (_, p), wp in slot_map.items() if p == 7]
    effective_p7 = p7_durs[0] if p7_durs else int(getattr(solver_input.config, "p7_duration_minutes", 45) or 45)
    return slot_map, effective_p7


def _classify_room_slot_usage(
    room_type: str,
    sessions_in_slot: list[SolverSessionSnapshot],
) -> tuple[str, str, str]:
    """Return (session_type, usage_category, usage_classification) for an occupied room slot."""
    rtype = (room_type or "").upper()
    has_pr = any(s.session_type == "PRACTICAL" for s in sessions_in_slot)
    has_non_pr = any(s.session_type != "PRACTICAL" for s in sessions_in_slot)
    primary_st = sessions_in_slot[0].session_type if sessions_in_slot else "THEORY"
    session_type = "MIXED" if (has_pr and has_non_pr) else ("PRACTICAL" if has_pr else primary_st)

    if rtype == "CLASSROOM":
        if has_pr and not has_non_pr:
            return session_type, "CLASSROOM_PRACTICAL", "Classroom used for practical"
        if has_pr and has_non_pr:
            return session_type, "CLASSROOM_PRACTICAL", "Classroom used for practical & lecture (clash)"
        label_kind = "lecture" if primary_st in ("THEORY", "TRAINING", "SPECIAL") else primary_st.lower()
        return session_type, "CLASSROOM_LECTURE", f"Classroom used for {label_kind}"

    if rtype == "LAB":
        if has_pr:
            return session_type, "LAB_PRACTICAL", "Laboratory used for practical"
        label_kind = "lecture" if primary_st == "THEORY" else primary_st.lower()
        return session_type, "LAB_SESSION", f"Laboratory used for {label_kind}"

    nice_room = (room_type or "Room").replace("_", " ").title()
    if has_pr:
        return session_type, "OTHER_PRACTICAL", f"{nice_room} used for practical"
    label_kind = "lecture" if primary_st == "THEORY" else primary_st.lower()
    return session_type, "OTHER_LECTURE", f"{nice_room} used for {label_kind}"


def compute_room_utilization(
    solver_input: SolverInput,
    sessions: list[SolverSessionSnapshot],
    *,
    p7_activities: dict[tuple[int, int], dict] | None = None,
) -> RoomUtilizationSummary:
    """Compute room-wise occupancy and free capacity across all configured physical rooms."""
    slot_map, p7_mins = _resolve_working_slot_map(solver_input)
    blocked_room_slots = set(solver_input.blocked_room_slots or [])
    fac_by_id = {f.id: f for f in solver_input.faculty}
    home_div_by_room: dict[int, str] = {
        d.home_classroom_id: d.name
        for d in solver_input.divisions
        if d.home_classroom_id is not None
    }

    p7_room_act_titles: dict[tuple[int, int], str] = {}
    if p7_activities:
        for entry in p7_activities.values():
            if isinstance(entry, dict) and entry.get("room_id") is not None:
                p7_room_act_titles[(int(entry["room_id"]), int(entry.get("day_of_week", 0)))] = entry.get("title", "")

    excluded_breaks = list(solver_input.excluded_breaks or [])
    if not excluded_breaks and solver_input.working_periods:
        seen_breaks: set[tuple[int, str]] = set()
        for wp in solver_input.working_periods:
            if wp.duration_minutes > 0 and any(tok in (wp.slot_category or "").upper() for tok in ("BREAK", "LUNCH", "RECESS")):
                bkey = (wp.period_no, wp.slot_category)
                if bkey not in seen_breaks:
                    seen_breaks.add(bkey)
                    excluded_breaks.append(
                        {
                            "label": wp.slot_category,
                            "start_time": wp.start_time,
                            "end_time": wp.end_time,
                            "duration_minutes": wp.duration_minutes,
                        }
                    )

    room_slot_academic: dict[tuple[int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)
    room_slot_non_acad_p7: dict[tuple[int, int, int], str] = {}
    for s in sessions:
        acad = _is_academic_session(s)
        for p in _covered_periods(s):
            if (s.day_of_week, p) not in slot_map:
                continue
            if acad:
                room_slot_academic[(s.room_id, s.day_of_week, p)].append(s)
            elif p == 7 and (s.room_id, s.day_of_week, p) not in room_slot_non_acad_p7:
                room_slot_non_acad_p7[(s.room_id, s.day_of_week, p)] = s.custom_label or s.subject_short_name or "Activity"

    working_days = sorted({d for (d, _) in slot_map.keys()}) or list(range(5))
    periods_per_day = len({p for (_, p) in slot_map.keys()})
    base_hours_per_week = round(sum(wp.duration_minutes for wp in slot_map.values()) / 60.0, 2)

    # Separate Classroom Utilization strictly from Lab Utilization: classrooms ONLY
    rooms_ordered = sorted(
        (r for r in solver_input.rooms if (r.room_type or "").upper() == "CLASSROOM"),
        key=lambda r: r.code,
    )

    rooms_out: list[RoomUtilizationRoom] = []
    for room in rooms_ordered:
        heatmap: list[RoomSlotHeatCell] = []
        free_slots: list[dict] = []
        daily_summary: list[RoomDayUtilization] = []
        daily_occ_hours: dict[str, float] = {}
        daily_pct: dict[str, float] = {}

        rm_total_avail = 0.0
        rm_total_occ = 0.0
        rm_lec_hours = 0.0
        rm_prac_hours = 0.0
        rm_cls_prac_hours = 0.0
        rm_occ_periods = 0
        rm_blocked_count = 0

        for d_idx in working_days:
            d_name = DAY_SHORT_NAMES[d_idx]
            d_full = DAY_FULL_NAMES[d_idx]
            day_avail = 0.0
            day_occ = 0.0
            day_lec = 0.0
            day_prac = 0.0
            day_cls_prac = 0.0
            day_free_nos: list[int] = []
            day_occ_periods = 0

            day_periods = sorted(p for (dd, p) in slot_map.keys() if dd == d_idx)
            for p_no in day_periods:
                wp = slot_map[(d_idx, p_no)]
                is_blocked = (not getattr(room, "active", True)) or ((room.id, d_idx, p_no) in blocked_room_slots)
                acad_list = room_slot_academic.get((room.id, d_idx, p_no), [])
                p7_title = (
                    room_slot_non_acad_p7.get((room.id, d_idx, p_no), "")
                    or p7_room_act_titles.get((room.id, d_idx), "")
                )
                tr_label = f"{wp.start_time}–{wp.end_time}" if wp.start_time and wp.end_time else f"P{p_no}"

                if is_blocked:
                    rm_blocked_count += 1
                    has_violation = len(acad_list) > 0
                    det_list: list[RoomCellSessionDetail] = []
                    for s in acad_list:
                        stype, ucat, ucls = _classify_room_slot_usage(room.room_type, [s])
                        f_obj = fac_by_id.get(s.faculty_id) if s.faculty_id else None
                        det_list.append(
                            RoomCellSessionDetail(
                                session_id=s.session_id,
                                division_id=s.division_id,
                                division_name=s.division_name,
                                subject_id=s.subject_id,
                                subject_name=s.subject_name or s.custom_label or s.subject_short_name,
                                subject_short_name=s.subject_short_name or s.custom_label or "SUBJ",
                                faculty_id=s.faculty_id,
                                faculty_code=s.display_faculty_code,
                                faculty_name=f_obj.full_name if f_obj else ("" if s.display_faculty_code == "NONE" else s.display_faculty_code),
                                practical_group_name=s.practical_group_name or "",
                                session_type=s.session_type,
                                is_locked=s.is_locked,
                                usage_category=ucat,
                                usage_classification=ucls,
                            )
                        )
                    heatmap.append(
                        RoomSlotHeatCell(
                            day_of_week=d_idx,
                            day_name=d_name,
                            day_label=d_full,
                            period_no=p_no,
                            start_time=wp.start_time,
                            end_time=wp.end_time,
                            time_range_label=tr_label,
                            duration_minutes=wp.duration_minutes,
                            available_hours=0.0,
                            occupied_hours=0.0,
                            free_hours=0.0,
                            utilization_pct=0.0,
                            occupied=has_violation,
                            is_available=False,
                            is_p7=(p_no == 7),
                            is_locked=any(s.is_locked for s in acad_list),
                            has_conflict=has_violation,
                            session_type=det_list[0].session_type if det_list else "UNAVAILABLE",
                            usage_category="UNAVAILABLE",
                            usage_classification="Unavailable (Configured Restriction)",
                            division_name=", ".join(dict.fromkeys(d.division_name for d in det_list)),
                            subject_name=", ".join(dict.fromkeys(d.subject_name for d in det_list)),
                            subject_short_name=", ".join(dict.fromkeys(d.subject_short_name for d in det_list)),
                            faculty_code=", ".join(dict.fromkeys(d.faculty_code for d in det_list if d.faculty_code)),
                            faculty_name=", ".join(dict.fromkeys(d.faculty_name for d in det_list if d.faculty_name)),
                            batch_name=", ".join(dict.fromkeys(d.practical_group_name for d in det_list if d.practical_group_name)),
                            p7_activity_title=p7_title if p_no == 7 else "",
                            session_ids=[s.session_id for s in acad_list if s.session_id is not None],
                            sessions=det_list,
                        )
                    )
                    continue

                slot_avail = round(wp.duration_minutes / 60.0, 4)
                day_avail += slot_avail

                if not acad_list:
                    day_free_nos.append(p_no)
                    free_slots.append(
                        {
                            "day_of_week": d_idx,
                            "day_name": d_name,
                            "day_label": d_full,
                            "period_no": p_no,
                            "duration_minutes": wp.duration_minutes,
                            "start_time": wp.start_time,
                            "end_time": wp.end_time,
                            "time_range_label": tr_label,
                            "p7_activity_title": p7_title if p_no == 7 else "",
                        }
                    )
                    heatmap.append(
                        RoomSlotHeatCell(
                            day_of_week=d_idx,
                            day_name=d_name,
                            day_label=d_full,
                            period_no=p_no,
                            start_time=wp.start_time,
                            end_time=wp.end_time,
                            time_range_label=tr_label,
                            duration_minutes=wp.duration_minutes,
                            available_hours=round(slot_avail, 2),
                            occupied_hours=0.0,
                            free_hours=round(slot_avail, 2),
                            utilization_pct=0.0,
                            occupied=False,
                            is_available=True,
                            is_p7=(p_no == 7),
                            is_locked=False,
                            has_conflict=False,
                            session_type="ACTIVITY" if (p_no == 7 and p7_title) else "FREE",
                            usage_category="FREE",
                            usage_classification="Free / Available",
                            p7_activity_title=p7_title if p_no == 7 else "",
                        )
                    )
                    continue

                # Physical room counted ONCE per occupied time slot regardless of batch/conflict count
                if p_no == 7:
                    occ_mins = max(
                        min(wp.duration_minutes, _extract_p7_override_minutes(s.notes) or wp.duration_minutes)
                        for s in acad_list
                    )
                else:
                    occ_mins = wp.duration_minutes
                occ_hrs = round(occ_mins / 60.0, 4)
                free_hrs = round(max(0.0, slot_avail - occ_hrs), 4)
                cell_pct = round((occ_mins / wp.duration_minutes) * 100.0, 1) if wp.duration_minutes > 0 else 100.0

                day_occ += occ_hrs
                day_occ_periods += 1
                rm_occ_periods += 1

                cell_stype, usage_cat, usage_cls = _classify_room_slot_usage(room.room_type, acad_list)
                has_pr = any(s.session_type == "PRACTICAL" for s in acad_list)
                has_non_pr = any(s.session_type != "PRACTICAL" for s in acad_list)
                if has_pr and has_non_pr:
                    day_lec += occ_hrs / 2.0
                    day_prac += occ_hrs / 2.0
                elif has_pr:
                    day_prac += occ_hrs
                    if (room.room_type or "").upper() == "CLASSROOM":
                        day_cls_prac += occ_hrs
                else:
                    day_lec += occ_hrs

                det_list = []
                for s in acad_list:
                    _, ucat, ucls = _classify_room_slot_usage(room.room_type, [s])
                    f_obj = fac_by_id.get(s.faculty_id) if s.faculty_id else None
                    det_list.append(
                        RoomCellSessionDetail(
                            session_id=s.session_id,
                            division_id=s.division_id,
                            division_name=s.division_name,
                            subject_id=s.subject_id,
                            subject_name=s.subject_name or s.custom_label or s.subject_short_name,
                            subject_short_name=s.subject_short_name or s.custom_label or "SUBJ",
                            faculty_id=s.faculty_id,
                            faculty_code=s.display_faculty_code,
                            faculty_name=f_obj.full_name if f_obj else ("" if s.display_faculty_code == "NONE" else s.display_faculty_code),
                            practical_group_name=s.practical_group_name or "",
                            session_type=s.session_type,
                            is_locked=s.is_locked,
                            usage_category=ucat,
                            usage_classification=ucls,
                        )
                    )

                heatmap.append(
                    RoomSlotHeatCell(
                        day_of_week=d_idx,
                        day_name=d_name,
                        day_label=d_full,
                        period_no=p_no,
                        start_time=wp.start_time,
                        end_time=wp.end_time,
                        time_range_label=tr_label,
                        duration_minutes=wp.duration_minutes,
                        available_hours=round(slot_avail, 2),
                        occupied_hours=round(occ_hrs, 2),
                        free_hours=round(free_hrs, 2),
                        utilization_pct=cell_pct,
                        occupied=True,
                        is_available=True,
                        is_p7=(p_no == 7),
                        is_locked=any(s.is_locked for s in acad_list),
                        has_conflict=len(acad_list) > 1,
                        session_type=cell_stype,
                        usage_category=usage_cat,
                        usage_classification=usage_cls,
                        division_name=", ".join(dict.fromkeys(d.division_name for d in det_list if d.division_name)),
                        subject_name=", ".join(dict.fromkeys(d.subject_name for d in det_list if d.subject_name)),
                        subject_short_name=", ".join(dict.fromkeys(d.subject_short_name for d in det_list if d.subject_short_name)),
                        faculty_code=", ".join(dict.fromkeys(d.faculty_code for d in det_list if d.faculty_code and d.faculty_code != "NONE")) or ("NONE" if any(d.faculty_code == "NONE" for d in det_list) else ""),
                        faculty_name=", ".join(dict.fromkeys(d.faculty_name for d in det_list if d.faculty_name)) or ("External / None" if any(d.faculty_code == "NONE" for d in det_list) else ""),
                        batch_name=", ".join(dict.fromkeys(d.practical_group_name for d in det_list if d.practical_group_name)),
                        p7_activity_title=p7_title if p_no == 7 else "",
                        session_ids=[s.session_id for s in acad_list if s.session_id is not None],
                        sessions=det_list,
                    )
                )

            day_avail_r = round(day_avail, 2)
            day_occ_r = round(day_occ, 2)
            day_free_r = round(max(0.0, day_avail_r - day_occ_r), 2)
            d_pct = round((day_occ / day_avail) * 100.0, 1) if day_avail > 0 else 0.0

            rm_total_avail += day_avail
            rm_total_occ += day_occ
            rm_lec_hours += day_lec
            rm_prac_hours += day_prac
            rm_cls_prac_hours += day_cls_prac

            daily_occ_hours[d_name] = day_occ_r
            daily_pct[d_name] = d_pct
            daily_summary.append(
                RoomDayUtilization(
                    day_of_week=d_idx,
                    day_name=d_name,
                    day_label=d_full,
                    available_hours=day_avail_r,
                    occupied_hours=day_occ_r,
                    free_hours=day_free_r,
                    utilization_pct=d_pct,
                    lecture_hours=round(day_lec, 2),
                    practical_hours=round(day_prac, 2),
                    classroom_practical_hours=round(day_cls_prac, 2),
                    free_periods_count=len(day_free_nos),
                    occupied_periods_count=day_occ_periods,
                    free_period_nos=day_free_nos,
                )
            )

        max_d_pct = max((d.utilization_pct for d in daily_summary), default=0.0)
        min_d_pct = min((d.utilization_pct for d in daily_summary), default=0.0)
        heaviest_days = [d.day_name for d in daily_summary if max_d_pct > 0 and d.utilization_pct == max_d_pct]
        lightest_days = [d.day_name for d in daily_summary if d.utilization_pct == min_d_pct]

        rm_avail_r = round(rm_total_avail, 2)
        rm_occ_r = round(rm_total_occ, 2)
        rm_free_r = round(max(0.0, rm_avail_r - rm_occ_r), 2)
        rm_pct = round((rm_total_occ / rm_total_avail) * 100.0, 1) if rm_total_avail > 0 else 0.0

        rooms_out.append(
            RoomUtilizationRoom(
                room_id=room.id,
                room_code=room.code,
                room_name=getattr(room, "name", "") or f"Room {room.code}",
                room_type=room.room_type,
                capacity=room.capacity,
                floor=getattr(room, "floor", None),
                home_division_name=home_div_by_room.get(room.id, ""),
                active=bool(getattr(room, "active", True)),
                blocked_slots_count=rm_blocked_count,
                available_hours=rm_avail_r,
                occupied_hours=rm_occ_r,
                free_hours=rm_free_r,
                utilization_pct=rm_pct,
                lecture_hours=round(rm_lec_hours, 2),
                practical_hours=round(rm_prac_hours, 2),
                classroom_practical_hours=round(rm_cls_prac_hours, 2),
                free_periods_count=len(free_slots),
                occupied_periods_count=rm_occ_periods,
                free_slots=free_slots,
                heaviest_days=heaviest_days,
                lightest_days=lightest_days,
                daily_summary=daily_summary,
                daily_occupied_hours=daily_occ_hours,
                daily_utilization_pct=daily_pct,
                heatmap=heatmap,
            )
        )

    tot_avail = round(sum(r.available_hours for r in rooms_out), 2)
    tot_occ = round(sum(r.occupied_hours for r in rooms_out), 2)
    tot_free = round(max(0.0, tot_avail - tot_occ), 2)
    overall_pct = round((tot_occ / tot_avail) * 100.0, 1) if tot_avail > 0 else 0.0

    cls_rooms = rooms_out
    cls_avail = tot_avail
    cls_occ = tot_occ
    cls_pct = overall_pct

    sorted_high = sorted(rooms_out, key=lambda r: (-r.utilization_pct, -r.occupied_hours, r.room_code))
    sorted_low = sorted(rooms_out, key=lambda r: (r.utilization_pct, -r.free_periods_count, r.room_code))
    sorted_free = sorted(rooms_out, key=lambda r: (-r.free_periods_count, -r.free_hours, r.room_code))

    return RoomUtilizationSummary(
        p7_duration_minutes=p7_mins,
        working_days_count=len(working_days),
        working_periods_per_day=periods_per_day,
        hours_per_room_week=base_hours_per_week,
        excluded_breaks=excluded_breaks,
        total_rooms=len(rooms_out),
        classroom_count=len(cls_rooms),
        lab_count=0,
        other_room_count=0,
        total_available_hours=tot_avail,
        occupied_hours=tot_occ,
        free_hours=tot_free,
        overall_utilization_pct=overall_pct,
        classroom_available_hours=cls_avail,
        classroom_occupied_hours=cls_occ,
        classroom_utilization_pct=cls_pct,
        lab_available_hours=0.0,
        lab_occupied_hours=0.0,
        lab_utilization_pct=0.0,
        total_lecture_hours=round(sum(r.lecture_hours for r in rooms_out), 2),
        total_practical_hours=round(sum(r.practical_hours for r in rooms_out), 2),
        classroom_practical_hours=round(sum(r.classroom_practical_hours for r in rooms_out), 2),
        total_free_periods=sum(r.free_periods_count for r in rooms_out),
        highest_utilized_rooms=[r.room_code for r in sorted_high[:3]],
        lowest_utilized_rooms=[r.room_code for r in sorted_low[:3]],
        most_free_periods_rooms=[r.room_code for r in sorted_free[:3]],
        rooms_with_classroom_practicals=[r.room_code for r in cls_rooms if r.classroom_practical_hours > 0],
        rooms=rooms_out,
    )


def validate_schedule(
    solver_input: SolverInput,
    sessions: list[SolverSessionSnapshot],
    unscheduled: list[SolverUnscheduledItem] | None = None,
) -> CrossCheckReport:
    """Verify zero hard conflicts, generate structured RED/YELLOW cards, and run cross-checks."""
    if unscheduled is None:
        unscheduled = compute_unscheduled_items(solver_input, sessions)

    hard_conflicts: list[str] = []
    warnings: list[str] = []
    notifications: list[ValidationNotification] = []

    def add_notif(
        severity: str,
        rule_code: str,
        title: str,
        explanation: str,
        *,
        division_name: str = "",
        day_of_week: int | None = None,
        start_period: int | None = None,
        subject_name: str = "",
        faculty_code: str = "",
        room_code: str = "",
        suggested_fix: str = "",
        affected_session_ids: list[int] | None = None,
    ) -> None:
        dn = DAY_SHORT_NAMES[day_of_week] if day_of_week is not None and 0 <= day_of_week < 5 else ""
        nid = f"{severity}_{rule_code}_{division_name}_{dn}_{start_period or 0}_{len(notifications)}"
        notifications.append(
            ValidationNotification(
                id=nid,
                severity=severity,
                rule_code=rule_code,
                title=title,
                division_name=division_name,
                day_of_week=day_of_week,
                day_name=dn,
                start_period=start_period,
                subject_name=subject_name,
                faculty_code=faculty_code,
                room_code=room_code,
                explanation=explanation,
                suggested_fix=suggested_fix,
                affected_session_ids=[sid for sid in (affected_session_ids or []) if sid is not None],
            )
        )

    rooms_by_id = {r.id: r for r in solver_input.rooms}
    divs_by_id = {d.id: d for d in solver_input.divisions}
    fac_by_id = {f.id: f for f in solver_input.faculty}

    allowed_labs_by_subj: dict[int, set[int]] = defaultdict(set)
    for pref in solver_input.room_preferences:
        allowed_labs_by_subj[pref.subject_id].add(pref.room_id)

    faculty_slot_sessions: dict[tuple[int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)
    room_slot_sessions: dict[tuple[int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)
    div_whole_slot: dict[tuple[int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)
    div_group_slot: dict[tuple[int, int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)
    div_any_group_slot: dict[tuple[int, int, int], list[SolverSessionSnapshot]] = defaultdict(list)

    p7_untouched = True
    classroom_only_theory = True
    lab_only_practical = True
    valid_2hr_blocks = {1, 3, 5}

    blocked_slots: set[tuple[int, int, int]] = set()
    blocked_room_slots: set[tuple[int, int, int]] = set(solver_input.blocked_room_slots or [])
    unavailable_days: set[tuple[int, int]] = set()
    groups_by_id = {g.id: g for g in solver_input.groups}
    req_att_by_id = {r.requirement_id: r.attendance_count for r in solver_input.requirements}
    for fac in solver_input.faculty:
        for comm in fac.commitments:
            if comm.commitment_type == "BLOCKED_SLOT" and comm.day_of_week is not None and comm.period_no is not None:
                blocked_slots.add((fac.id, comm.day_of_week, comm.period_no))
            elif comm.commitment_type == "UNAVAILABLE_DAY" and comm.day_of_week is not None:
                unavailable_days.add((fac.id, comm.day_of_week))

    cfg = solver_input.config
    for s in sessions:
        periods = _covered_periods(s)
        sid_list = [s.session_id] if s.session_id is not None else []
        s_label = s.custom_label or s.subject_short_name or "Session"
        if s.day_of_week < 0 or s.day_of_week > 4 or any(p < 1 or p > 6 for p in periods):
            is_auth_p7 = (
                s.start_period == 7
                and s.duration_periods == 1
                and (
                    getattr(s, "allow_p7_slot", False)
                    or "[P7_AUTHORIZED]" in (getattr(s, "notes", "") or "")
                    or s.session_type in ("ACTIVITY", "TRAINING", "SPECIAL")
                )
            )
            if is_auth_p7:
                wmsg = f"Authorized P7 allocation — {s_label} ({s.division_name}) in Period 7"
                warnings.append(wmsg)
                add_notif(
                    "YELLOW", "AUTHORIZED_P7_ALLOCATION", "Authorized P7 allocation", wmsg,
                    division_name=s.division_name, day_of_week=s.day_of_week, start_period=7,
                    subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=s.room_code,
                    suggested_fix="Managed via Flexible P7 slot settings and Option A/B/C controls.",
                    affected_session_ids=sid_list,
                )
            else:
                p7_untouched = False
                if cfg.enforce_p7_outside_syllabus:
                    msg = f"Session {s_label} ({s.division_name}) uses non-P1..P6 slot day={s.day_of_week} periods={periods}"
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "P7_OR_OUT_OF_RANGE", "Invalid period range (P7 restricted)", msg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                        subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=s.room_code,
                        suggested_fix="Move session inside regular P1-P6 teaching periods or authorize P7 replacement.",
                        affected_session_ids=sid_list,
                    )
                else:
                    wmsg = f"Special P7 allocation — {s_label} ({s.division_name}) scheduled in Period {s.start_period}"
                    warnings.append(wmsg)
                    add_notif(
                        "YELLOW", "P7_CUSTOM_ALLOCATION", "Scheduled in P7 activity slot", wmsg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                        subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=s.room_code,
                        suggested_fix="Allowed under custom/handmade policy; move to P1-P6 if standard P7 activities are preferred.",
                        affected_session_ids=sid_list,
                    )

        if s.duration_periods == 2 and s.start_period not in valid_2hr_blocks:
            msg = f"Continuous 2-hr block {s_label} ({s.division_name}) starts at P{s.start_period} and crosses a break"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "BREAK_SPAN_INVALID", "Practical spans scheduled break", msg,
                division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=s.room_code,
                suggested_fix="Place 2-hr block at P1-P2, P3-P4, or P5-P6, or use Split 1+1 across break.",
                affected_session_ids=sid_list,
            )

        room = rooms_by_id.get(s.room_id)
        if not room:
            msg = f"Unknown room_id={s.room_id} on {s_label}"
            hard_conflicts.append(msg)
            add_notif("RED", "UNKNOWN_ROOM", "Unknown room assignment", msg, division_name=s.division_name, affected_session_ids=sid_list)
        else:
            if s.session_type in ("THEORY", "TUTORIAL", "PROJECT") and room.room_type != "CLASSROOM":
                classroom_only_theory = False
                if cfg.enforce_classroom_only_theory:
                    msg = f"Lecture {s_label} ({s.division_name}) assigned to laboratory {room.code}"
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "CLASSROOM_ONLY_THEORY", "Lecture placed in laboratory", msg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                        subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=room.code,
                        suggested_fix="Move theory lecture to a designated CLASSROOM.", affected_session_ids=sid_list,
                    )
                else:
                    wmsg = f"Lecture {s_label} ({s.division_name}) placed in non-classroom {room.code}"
                    warnings.append(wmsg)
                    add_notif(
                        "YELLOW", "CLASSROOM_ONLY_THEORY", "Lecture placed in laboratory", wmsg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                        subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=room.code,
                        affected_session_ids=sid_list,
                    )
            if s.session_type == "PRACTICAL":
                # Classrooms and labs are both valid practical venues; only explicit strict override triggers a rule error
                if room.room_type != "LAB" and cfg.enforce_lab_only_practical:
                    lab_only_practical = False
                    msg = f"Practical {s_label} ({s.division_name}) placed in classroom {room.code}"
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "LAB_ONLY_PRACTICAL", "Practical placed in non-lab classroom", msg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                        subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=room.code,
                        suggested_fix="Assign an eligible LAB room or disable strict lab-only policy.", affected_session_ids=sid_list,
                    )
            if not getattr(room, "active", True):
                msg = f"Inactive room {room.code} assigned to {s_label} ({s.division_name})"
                hard_conflicts.append(msg)
                add_notif(
                    "RED", "ROOM_INACTIVE", f"Inactive room ({room.code})", msg,
                    division_name=s.division_name, day_of_week=s.day_of_week, start_period=s.start_period,
                    subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=room.code,
                    suggested_fix=f"Select an active room instead of inactive Room {room.code}.", affected_session_ids=sid_list,
                )

        for p in periods:
            if room and (room.id, s.day_of_week, p) in blocked_room_slots:
                dn = DAY_SHORT_NAMES[s.day_of_week] if 0 <= s.day_of_week < 5 else str(s.day_of_week)
                msg = f"Room {room.code} is unavailable/restricted on {dn} P{p} ({s.division_name}:{s_label})"
                hard_conflicts.append(msg)
                add_notif(
                    "RED", "ROOM_UNAVAILABLE", f"Room restricted ({room.code})", msg,
                    division_name=s.division_name, day_of_week=s.day_of_week, start_period=p,
                    subject_name=s.subject_name or s_label, faculty_code=s.display_faculty_code, room_code=room.code,
                    suggested_fix=f"Move session to a free period or alternate room where {room.code} is not restricted.",
                    affected_session_ids=sid_list,
                )
            if s.faculty_id is not None:
                faculty_slot_sessions[(s.faculty_id, s.day_of_week, p)].append(s)
                if (s.faculty_id, s.day_of_week, p) in blocked_slots or (s.faculty_id, s.day_of_week) in unavailable_days:
                    fcode = fac_by_id[s.faculty_id].code if s.faculty_id in fac_by_id else str(s.faculty_id)
                    msg = f"Faculty {fcode} scheduled during unavailability/commitment on {DAY_SHORT_NAMES[s.day_of_week] if 0<=s.day_of_week<5 else s.day_of_week} P{p}"
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "FACULTY_UNAVAILABLE", f"Faculty unavailable ({fcode})", msg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=p,
                        subject_name=s.subject_name, faculty_code=fcode, room_code=s.room_code,
                        suggested_fix="Reassign session to an eligible available faculty or move to an open slot.",
                        affected_session_ids=sid_list,
                    )

            if s.secondary_faculty_id is not None:
                faculty_slot_sessions[(s.secondary_faculty_id, s.day_of_week, p)].append(s)
                if (s.secondary_faculty_id, s.day_of_week, p) in blocked_slots or (s.secondary_faculty_id, s.day_of_week) in unavailable_days:
                    fcode = fac_by_id[s.secondary_faculty_id].code if s.secondary_faculty_id in fac_by_id else str(s.secondary_faculty_id)
                    msg = f"Provisional co-faculty {fcode} unavailable on {DAY_SHORT_NAMES[s.day_of_week] if 0<=s.day_of_week<5 else s.day_of_week} P{p}"
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "FACULTY_UNAVAILABLE", f"Co-faculty unavailable ({fcode})", msg,
                        division_name=s.division_name, day_of_week=s.day_of_week, start_period=p,
                        subject_name=s.subject_name, faculty_code=s.display_faculty_code, room_code=s.room_code,
                        suggested_fix="Verify attribution or move to a mutually free period.", affected_session_ids=sid_list,
                    )

            room_slot_sessions[(s.room_id, s.day_of_week, p)].append(s)

            if s.practical_group_id is None:
                div_whole_slot[(s.division_id, s.day_of_week, p)].append(s)
            else:
                div_group_slot[(s.division_id, s.practical_group_id, s.day_of_week, p)].append(s)
                div_any_group_slot[(s.division_id, s.day_of_week, p)].append(s)

    zero_faculty_conflicts = True
    for (fid, d, p), items in faculty_slot_sessions.items():
        if len(items) > 1:
            zero_faculty_conflicts = False
            fcode = fac_by_id[fid].code if fid in fac_by_id else str(fid)
            fname = fac_by_id[fid].full_name if fid in fac_by_id else fcode
            labels = ", ".join(f"{i.division_name}:{i.subject_short_name}" for i in items)
            msg = f"Faculty conflict — {fname} ({fcode}) is assigned simultaneously on {DAY_SHORT_NAMES[d] if 0<=d<5 else d} P{p}: {labels}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "FACULTY_CONFLICT", f"Faculty clash ({fcode})", msg,
                division_name=", ".join(sorted({i.division_name for i in items})),
                day_of_week=d, start_period=p,
                subject_name=", ".join(sorted({i.subject_short_name for i in items})),
                faculty_code=fcode,
                suggested_fix=f"Move one of {fcode}'s conflicting sessions or assign an eligible substitute faculty.",
                affected_session_ids=[i.session_id for i in items if i.session_id is not None],
            )

    zero_room_conflicts = True
    for (rid, d, p), items in room_slot_sessions.items():
        if len(items) > 1:
            zero_room_conflicts = False
            room = rooms_by_id.get(rid)
            rcode = room.code if room else str(rid)
            is_lab = room and room.room_type == "LAB"
            labels = ", ".join(f"{i.division_name}:{i.subject_short_name}" for i in items)
            msg = f"{'Laboratory' if is_lab else 'Classroom'} clash — Room {rcode} double booked on {DAY_SHORT_NAMES[d] if 0<=d<5 else d} P{p}: {labels}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "LAB_CONFLICT" if is_lab else "ROOM_CONFLICT",
                f"{'Laboratory' if is_lab else 'Classroom'} clash ({rcode})", msg,
                division_name=", ".join(sorted({i.division_name for i in items})),
                day_of_week=d, start_period=p, room_code=rcode,
                suggested_fix="Reallocate one session to an alternate free room or open slot.",
                affected_session_ids=[i.session_id for i in items if i.session_id is not None],
            )

    zero_div_group_conflicts = True
    for (div_id, d, p), witems in div_whole_slot.items():
        dname = divs_by_id[div_id].name if div_id in divs_by_id else str(div_id)
        if len(witems) > 1:
            zero_div_group_conflicts = False
            msg = f"Class clash — {dname} has {len(witems)} lectures on {DAY_SHORT_NAMES[d] if 0<=d<5 else d} P{p}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "DIVISION_CLASH", f"Class clash ({dname})", msg,
                division_name=dname, day_of_week=d, start_period=p,
                suggested_fix="Move one lecture to an open theory slot.",
                affected_session_ids=[i.session_id for i in witems if i.session_id is not None],
            )
        if (div_id, d, p) in div_any_group_slot:
            zero_div_group_conflicts = False
            g_items = div_any_group_slot[(div_id, d, p)]
            msg = f"Class overlap — {dname} has a whole-class lecture overlapping practical batch session(s) on {DAY_SHORT_NAMES[d] if 0<=d<5 else d} P{p}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "DIVISION_PRACTICAL_CLASH", f"Lecture vs lab clash ({dname})", msg,
                division_name=dname, day_of_week=d, start_period=p,
                suggested_fix="Separate whole-class lecture from practical block.",
                affected_session_ids=[i.session_id for i in witems + g_items if i.session_id is not None],
            )

    for (div_id, gid, d, p), gitems in div_group_slot.items():
        if len(gitems) > 1:
            zero_div_group_conflicts = False
            dname = divs_by_id[div_id].name if div_id in divs_by_id else str(div_id)
            msg = f"Batch clash — Group {gid} in {dname} has simultaneous practicals on {DAY_SHORT_NAMES[d] if 0<=d<5 else d} P{p}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "BATCH_CLASH", f"Batch clash ({dname})", msg,
                division_name=dname, day_of_week=d, start_period=p,
                affected_session_ids=[i.session_id for i in gitems if i.session_id is not None],
            )

    # Check VMJ / PG single Marathi theory session rule
    marathi_th = [s for s in sessions if s.division_name == "SE-A" and "Marathi" in s.subject_name and s.session_type == "THEORY"]
    vmj_pg_single_session = len(marathi_th) <= 1
    if not vmj_pg_single_session:
        hard_conflicts.append("Duplicate SE-A Marathi theory session detected")
        add_notif(
            "RED", "DUPLICATE_MARATHI", "Duplicate SE-A Marathi lecture",
            "Only one 1h Marathi lecture is allowed for SE-A.", division_name="SE-A",
            affected_session_ids=[s.session_id for s in marathi_th if s.session_id is not None],
        )
    if len(marathi_th) == 1 and marathi_th[0].display_faculty_code == "VMJ / PG":
        wmsg = "SE-A Marathi theory lecture carries provisional attribution 'VMJ / PG' (PENDING VERIFICATION)"
        warnings.append(wmsg)
        add_notif(
            "YELLOW", "PROVISIONAL_ATTRIBUTION", "Provisional attribution (VMJ / PG)", wmsg,
            division_name="SE-A", day_of_week=marathi_th[0].day_of_week, start_period=marathi_th[0].start_period,
            subject_name=marathi_th[0].subject_name, faculty_code="VMJ / PG",
            affected_session_ids=[marathi_th[0].session_id] if marathi_th[0].session_id else [],
        )

    # Check SE-A & SE-B separation for shared subjects
    se_shared_separated = True
    for subj_kw in ("Project Management", "Environmental Awareness", "Entrepreneurship Skill Development"):
        matches = [s for s in sessions if s.division_name in ("SE-A", "SE-B") and subj_kw.lower() in s.subject_name.lower() and s.session_type != "PRACTICAL"]
        slot_sigs = defaultdict(list)
        for m in matches:
            for p in _covered_periods(m):
                slot_sigs[(m.day_of_week, p)].append(m)
        for (d, p), ms in slot_sigs.items():
            divs = [m.division_name for m in ms]
            if len(set(divs)) > 1:
                se_shared_separated = False
                msg = f"Shared subject {subj_kw} combined across divisions {divs} on {DAY_SHORT_NAMES[d]} P{p}"
                hard_conflicts.append(msg)
                add_notif(
                    "RED", "SE_SHARED_COMBINED", f"SE shared subject combined ({subj_kw})", msg,
                    division_name=", ".join(sorted(set(divs))), day_of_week=d, start_period=p, subject_name=subj_kw,
                    affected_session_ids=[m.session_id for m in ms if m.session_id is not None],
                )

    # Hours reconciliation: check excess duplicates & exact missing hours vs unscheduled
    sched_hours_by_req: dict[int, int] = defaultdict(int)
    for s in sessions:
        if s.requirement_id is not None:
            sched_hours_by_req[s.requirement_id] += s.duration_periods

    unsched_hours_by_req = {u.requirement_id: u.remaining_hours for u in unscheduled}
    hours_reconciled = True
    zero_duplicate_sessions = True
    for req in solver_input.requirements:
        if req.is_excluded or getattr(req, "is_supplementary", False):
            continue
        expected = req.weekly_hours * max(1, len(req.group_ids))
        sched_cnt = sched_hours_by_req[req.requirement_id]
        actual = sched_cnt + unsched_hours_by_req.get(req.requirement_id, 0)
        if sched_cnt > expected:
            zero_duplicate_sessions = False
            hours_reconciled = False
            msg = f"Duplicate/excess hours for {req.division_name} {req.subject_short_name}: scheduled={sched_cnt}h > required={expected}h"
            if cfg.enforce_excess_hours_as_hard:
                hard_conflicts.append(msg)
                add_notif(
                    "RED", "DUPLICATE_HOURS", f"Excess hours ({req.division_name} {req.subject_short_name})", msg,
                    division_name=req.division_name, subject_name=req.subject_name, faculty_code=req.display_faculty_code,
                )
            else:
                warnings.append(msg)
                add_notif(
                    "YELLOW", "CURRICULUM_HOURS_DEVIATION", f"Custom hours ({req.division_name} {req.subject_short_name})", msg,
                    division_name=req.division_name, subject_name=req.subject_name, faculty_code=req.display_faculty_code,
                )
        elif expected != actual and not cfg.allow_partial_draft:
            hours_reconciled = False
            msg = f"Requirement {req.requirement_id} ({req.division_name} {req.subject_short_name}) mismatch: expected={expected}, accounted={actual}"
            hard_conflicts.append(msg)
            add_notif(
                "RED", "MISSING_HOURS", f"Missing hours ({req.division_name} {req.subject_short_name})", msg,
                division_name=req.division_name, subject_name=req.subject_name, faculty_code=req.display_faculty_code,
            )

    if unscheduled:
        wmsg = f"{len(unscheduled)} requirement(s) have unscheduled overflow hours beyond P1-P6 (30-slot) capacity."
        warnings.append(wmsg)

    # Rules 1, 2, 3: Max 2 practical slots per class per day, >= 3 lecture-only mornings, morning practicals <= 2 days
    max_2_practical_slots_per_day = True
    min_3_lecture_only_mornings = True
    morning_practicals_max_2_days = True
    whole_hours_by_div: dict[int, int] = defaultdict(int)
    for req in solver_input.requirements:
        if not req.is_excluded and req.division_id is not None and not req.group_ids:
            whole_hours_by_div[req.division_id] += req.weekly_hours

    for div in solver_input.divisions:
        div_sessions = [s for s in sessions if s.division_id == div.id]
        lec_mornings = 0
        morn_pracs = 0
        daily_loads: list[int] = []

        for d in range(5):
            prac_sessions_d = [
                s for s in div_sessions
                if s.day_of_week == d and (s.practical_group_id is not None or s.session_type == "PRACTICAL")
            ]
            prac_units_d = {_prac_unit_key(s) for s in prac_sessions_d}
            if len(prac_units_d) > cfg.max_practical_blocks_per_day_per_div:
                max_2_practical_slots_per_day = False
                msg = (
                    f"Practical limit exceeded — {div.name} has {len(prac_units_d)} practical slots on "
                    f"{DAY_SHORT_NAMES[d]}. Maximum permitted: {cfg.max_practical_blocks_per_day_per_div}."
                )
                if cfg.enforce_max_2_practical_slots:
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "MAX_2_PRACTICAL_SLOTS", f"Practical limit exceeded ({div.name} {DAY_SHORT_NAMES[d]})", msg,
                        division_name=div.name, day_of_week=d,
                        suggested_fix=f"Move one practical slot on {DAY_SHORT_NAMES[d]} to another weekday with <2 practical slots.",
                        affected_session_ids=[s.session_id for s in prac_sessions_d if s.session_id is not None],
                    )
                else:
                    warnings.append(msg)
                    add_notif(
                        "YELLOW", "MAX_2_PRACTICAL_SLOTS", f"Practical limit exceeded ({div.name} {DAY_SHORT_NAMES[d]})", msg,
                        division_name=div.name, day_of_week=d,
                        affected_session_ids=[s.session_id for s in prac_sessions_d if s.session_id is not None],
                    )

            pr_periods_d = {p for s in prac_sessions_d for p in _covered_periods(s)}
            morn_ps = cfg.morning_periods or [1, 2]
            morn_th_all = all(
                any(
                    s.day_of_week == d and s.practical_group_id is None and s.start_period <= mp < s.start_period + s.duration_periods
                    for s in div_sessions
                )
                for mp in morn_ps
            )
            morn_pr = any(p in morn_ps for p in pr_periods_d)
            if morn_th_all and not morn_pr:
                lec_mornings += 1
            if morn_pr:
                morn_pracs += 1

            # Check internal gap warning (YELLOW)
            occ_p = pr_periods_d | {
                p
                for s in div_sessions
                if s.day_of_week == d and s.practical_group_id is None
                for p in _covered_periods(s)
            }
            daily_loads.append(len(occ_p))
            if occ_p:
                gap_cnt = (max(occ_p) - min(occ_p) + 1) - len(occ_p)
                if gap_cnt > 0:
                    wmsg = f"Schedule gap — {div.name} has {gap_cnt} idle period(s) on {DAY_SHORT_NAMES[d]}."
                    warnings.append(wmsg)
                    add_notif(
                        "YELLOW", "DAILY_GAP_DETECTED", f"Schedule gap ({div.name} {DAY_SHORT_NAMES[d]})", wmsg,
                        division_name=div.name, day_of_week=d,
                        suggested_fix="Compact sessions on this day to remove idle waiting periods.",
                    )

        min_req_mornings = cfg.min_lecture_only_mornings_per_div
        if whole_hours_by_div[div.id] >= 2 * min_req_mornings:
            if lec_mornings < min_req_mornings:
                min_3_lecture_only_mornings = False
                msg = (
                    f"Lecture-only morning pending — {div.name} has {lec_mornings} genuine lecture-only "
                    f"morning(s) (minimum {min_req_mornings} required)."
                )
                if cfg.allow_partial_draft and morn_pracs <= (5 - min_req_mornings):
                    if div_sessions:
                        warnings.append(msg)
                        add_notif(
                            "YELLOW", "LECTURE_ONLY_MORNING_PROGRESS", f"Lecture mornings {lec_mornings}/{min_req_mornings} ({div.name})", msg,
                            division_name=div.name,
                            suggested_fix=f"Ensure P1 & P2 stay lecture-only on {min_req_mornings - lec_mornings} more weekday(s).",
                        )
                elif cfg.enforce_min_3_lecture_mornings:
                    hard_conflicts.append(msg.replace("pending", "violated"))
                    add_notif(
                        "RED", "LECTURE_ONLY_MORNING_VIOLATED", f"Lecture-only morning violated ({div.name})", msg.replace("pending", "violated"),
                        division_name=div.name,
                        suggested_fix="Move morning practical out of P1-P2 or fill P1 & P2 with classroom lectures.",
                    )
                else:
                    warnings.append(msg)
                    add_notif("YELLOW", "LECTURE_ONLY_MORNING_VIOLATED", f"Lecture-only morning warning ({div.name})", msg, division_name=div.name)
            if morn_pracs > (5 - min_req_mornings):
                morning_practicals_max_2_days = False
                msg = f"{div.name} has morning practicals (P1/P2) on {morn_pracs} days (maximum {5 - min_req_mornings} permitted)."
                if cfg.enforce_min_3_lecture_mornings:
                    hard_conflicts.append(msg)
                    add_notif(
                        "RED", "MORNING_PRAC_LIMIT", f"Too many morning practicals ({div.name})", msg,
                        division_name=div.name,
                        suggested_fix="Ensure at least 3 days remain lecture-only in P1-P2.",
                    )
                else:
                    warnings.append(msg)
                    add_notif("YELLOW", "MORNING_PRAC_LIMIT", f"Morning practicals warning ({div.name})", msg, division_name=div.name)

        if daily_loads and max(daily_loads) - min(daily_loads) >= 3 and sum(daily_loads) >= 15:
            wmsg = f"Unbalanced daily load — {div.name} ranges from {min(daily_loads)}h to {max(daily_loads)}h across weekdays."
            warnings.append(wmsg)
            add_notif(
                "YELLOW", "UNBALANCED_WORKLOAD", f"Unbalanced daily load ({div.name})", wmsg,
                division_name=div.name,
                suggested_fix="Move a lecture from the heaviest day to the lightest day.",
            )

    # Soft Faculty Threshold Warnings (YELLOW)
    daily_thr = solver_input.config.max_faculty_daily_hours
    weekly_thr = solver_input.config.max_faculty_weekly_hours
    consec_thr = solver_input.config.max_faculty_consecutive_hours

    for fac in solver_input.faculty:
        fac_sessions = [s for s in sessions if s.faculty_id == fac.id or s.secondary_faculty_id == fac.id]
        fac_daily_thr = fac.max_daily_hours or daily_thr
        fac_weekly_thr = fac.max_weekly_hours or weekly_thr
        fac_consec_thr = fac.max_consecutive_hours or consec_thr

        weekly_hrs = sum(s.duration_periods for s in fac_sessions)
        if weekly_hrs > fac_weekly_thr:
            wmsg = f"Faculty weekly workload warning — {fac.full_name} ({fac.code}) has {weekly_hrs}h (> {fac_weekly_thr}h threshold)."
            warnings.append(wmsg)
            add_notif(
                "YELLOW", "FACULTY_WEEKLY_LOAD_HIGH", f"High weekly workload ({fac.code})", wmsg,
                faculty_code=fac.code, suggested_fix="Consider delegating a tutorial or batch practical.",
                affected_session_ids=[s.session_id for s in fac_sessions if s.session_id],
            )

        for d in range(5):
            day_slots = sorted({p for s in fac_sessions if s.day_of_week == d for p in _covered_periods(s)})
            day_teach = sum(s.duration_periods for s in fac_sessions if s.day_of_week == d)
            if day_teach > fac_daily_thr:
                wmsg = f"Faculty workload warning — {fac.code} has {day_teach}h on {DAY_SHORT_NAMES[d]} (threshold: {fac_daily_thr}h)."
                warnings.append(wmsg)
                add_notif(
                    "YELLOW", "FACULTY_DAILY_LOAD_HIGH", f"High daily load ({fac.code} {DAY_SHORT_NAMES[d]})", wmsg,
                    day_of_week=d, faculty_code=fac.code,
                    suggested_fix=f"Shift one of {fac.code}'s {DAY_SHORT_NAMES[d]} sessions to another day.",
                    affected_session_ids=[s.session_id for s in fac_sessions if s.day_of_week == d and s.session_id],
                )
            # Check consecutive hours run length
            max_run = 0
            cur_run = 0
            prev = -10
            for p in day_slots:
                cur_run = cur_run + 1 if p == prev + 1 else 1
                prev = p
                if cur_run > max_run:
                    max_run = cur_run
            if max_run > fac_consec_thr:
                wmsg = f"Consecutive sessions warning — {fac.code} has {max_run} back-to-back periods on {DAY_SHORT_NAMES[d]}."
                warnings.append(wmsg)
                add_notif(
                    "YELLOW", "FACULTY_CONSECUTIVE_HIGH", f"Consecutive load ({fac.code} {DAY_SHORT_NAMES[d]})", wmsg,
                    day_of_week=d, faculty_code=fac.code,
                    suggested_fix="Insert a break period between consecutive sessions.",
                )

    checks = {
        "p7_untouched": p7_untouched,
        "zero_faculty_conflicts": zero_faculty_conflicts,
        "zero_room_conflicts": zero_room_conflicts,
        "zero_division_group_conflicts": zero_div_group_conflicts,
        "classroom_only_theory": classroom_only_theory,
        "lab_only_practical": lab_only_practical,
        "se_shared_separated": se_shared_separated,
        "vmj_pg_single_session": vmj_pg_single_session,
        "hours_reconciled": hours_reconciled,
        "zero_duplicate_sessions": zero_duplicate_sessions,
        "max_2_practical_slots_per_day": max_2_practical_slots_per_day,
        "min_3_lecture_only_mornings": min_3_lecture_only_mornings,
        "morning_practicals_max_2_days": morning_practicals_max_2_days,
    }
    has_red = len(hard_conflicts) > 0
    has_yellow = any(n.severity == "YELLOW" for n in notifications)
    health = "INVALID" if has_red else ("WARNINGS" if has_yellow else "VALID")
    return CrossCheckReport(
        checks=checks,
        hard_conflicts=hard_conflicts,
        warnings=list(dict.fromkeys(warnings)),
        passed=not has_red,
        health=health,
        notifications=notifications,
    )


def _extract_first_int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text or "")
    return int(m.group(1)) if m else None


def _conflict_group_key(n: ValidationNotification) -> tuple:
    rc = n.rule_code
    if rc == "FACULTY_CONFLICT":
        return (rc, n.day_of_week, n.start_period, n.faculty_code)
    if rc in ("ROOM_CONFLICT", "LAB_CONFLICT"):
        return (rc, n.day_of_week, n.start_period, n.room_code)
    if rc == "SE_SHARED_COMBINED":
        return (rc, n.day_of_week, n.start_period, n.subject_name)
    if rc == "BATCH_CLASH":
        m = re.search(r"Group\s+(\d+)", n.explanation or "")
        return (rc, n.day_of_week, n.start_period, n.division_name, m.group(1) if m else "")
    if rc in ("DIVISION_CLASH", "DIVISION_PRACTICAL_CLASH"):
        return (rc, n.day_of_week, n.start_period, n.division_name)
    if rc == "MAX_2_PRACTICAL_SLOTS":
        return (rc, n.division_name, n.day_of_week)
    if rc in ("LECTURE_ONLY_MORNING_VIOLATED", "MORNING_PRAC_LIMIT", "DUPLICATE_MARATHI"):
        return (rc, n.division_name)
    if rc in ("DUPLICATE_HOURS", "MISSING_HOURS"):
        return (rc, n.division_name, n.subject_name)
    return (
        rc,
        n.day_of_week,
        n.start_period,
        n.division_name,
        n.faculty_code,
        n.room_code,
        tuple(sorted(sid for sid in n.affected_session_ids if sid > 0)),
    )


def _is_pre_existing_red(cand: ValidationNotification, base_matches: list[ValidationNotification]) -> bool:
    if not base_matches:
        return False
    c_ids = set(cand.affected_session_ids)
    if any(sid < 0 for sid in c_ids):
        return False
    rc = cand.rule_code
    if rc == "MAX_2_PRACTICAL_SLOTS":
        c_cnt = _extract_first_int(r"has\s+(\d+)\s+practical", cand.explanation)
        for bn in base_matches:
            b_ids = set(bn.affected_session_ids)
            b_cnt = _extract_first_int(r"has\s+(\d+)\s+practical", bn.explanation)
            if c_ids.issubset(b_ids) and (c_cnt is None or b_cnt is None or c_cnt <= b_cnt):
                return True
        return False
    if rc == "LECTURE_ONLY_MORNING_VIOLATED":
        c_cnt = _extract_first_int(r"has\s+(\d+)\s+genuine", cand.explanation)
        for bn in base_matches:
            b_cnt = _extract_first_int(r"has\s+(\d+)\s+genuine", bn.explanation)
            if c_cnt is not None and b_cnt is not None and c_cnt >= b_cnt:
                return True
        return False
    if rc == "MORNING_PRAC_LIMIT":
        c_cnt = _extract_first_int(r"on\s+(\d+)\s+days", cand.explanation)
        for bn in base_matches:
            b_cnt = _extract_first_int(r"on\s+(\d+)\s+days", bn.explanation)
            if c_cnt is not None and b_cnt is not None and c_cnt <= b_cnt:
                return True
        return False
    if rc == "DUPLICATE_HOURS":
        c_cnt = _extract_first_int(r"scheduled=(\d+)h", cand.explanation)
        for bn in base_matches:
            b_cnt = _extract_first_int(r"scheduled=(\d+)h", bn.explanation)
            if c_cnt is not None and b_cnt is not None and c_cnt <= b_cnt:
                return True
        return False
    if rc == "MISSING_HOURS":
        c_exp = _extract_first_int(r"expected=(\d+)", cand.explanation)
        c_act = _extract_first_int(r"accounted=(\d+)", cand.explanation)
        for bn in base_matches:
            b_exp = _extract_first_int(r"expected=(\d+)", bn.explanation)
            b_act = _extract_first_int(r"accounted=(\d+)", bn.explanation)
            if None not in (c_exp, c_act, b_exp, b_act) and abs(c_exp - c_act) <= abs(b_exp - b_act):
                return True
        return False
    if c_ids:
        for bn in base_matches:
            if c_ids.issubset(set(bn.affected_session_ids)):
                return True
        return False
    return any(cand.explanation == bn.explanation for bn in base_matches)


def evaluate_move_impact(
    solver_input: SolverInput,
    baseline_sessions: list[SolverSessionSnapshot],
    candidate_sessions: list[SolverSessionSnapshot],
    *,
    locked_violation_msg: str | None = None,
    summary_context: str = "",
) -> MoveValidationResult:
    """Validate a proposed timetable state against baseline to separate pre-existing vs newly introduced conflicts."""
    # Tag unsaved candidate blocks (session_id is None) with unique negative IDs so new clashes are detected accurately.
    tagged_candidates: list[SolverSessionSnapshot] = []
    temp_neg_id = -1
    for s in candidate_sessions:
        if s.session_id is None:
            tagged_candidates.append(s.model_copy(update={"session_id": temp_neg_id}))
            temp_neg_id -= 1
        else:
            tagged_candidates.append(s)

    base_unsched = compute_unscheduled_items(solver_input, baseline_sessions)
    cand_unsched = compute_unscheduled_items(solver_input, tagged_candidates)
    base_report = validate_schedule(solver_input, baseline_sessions, base_unsched)
    cand_report = validate_schedule(
        solver_input,
        tagged_candidates,
        base_unsched if cand_unsched == base_unsched else cand_unsched,
    )

    base_reds = [n for n in base_report.notifications if n.severity == "RED"]
    cand_reds = [n for n in cand_report.notifications if n.severity == "RED"]

    base_by_key: dict[tuple, list[ValidationNotification]] = defaultdict(list)
    for bn in base_reds:
        base_by_key[_conflict_group_key(bn)].append(bn)

    cand_keys: set[tuple] = set()
    pre_existing_conflicts: list[ValidationNotification] = []
    newly_introduced_conflicts: list[ValidationNotification] = []
    for cn in cand_reds:
        k = _conflict_group_key(cn)
        cand_keys.add(k)
        clean_cn = cn.model_copy(update={"affected_session_ids": [sid for sid in cn.affected_session_ids if sid > 0]})
        if _is_pre_existing_red(cn, base_by_key.get(k, [])):
            pre_existing_conflicts.append(clean_cn)
        else:
            newly_introduced_conflicts.append(clean_cn)

    resolved_conflicts: list[ValidationNotification] = [
        bn.model_copy(update={"affected_session_ids": [sid for sid in bn.affected_session_ids if sid > 0]})
        for bn in base_reds
        if _conflict_group_key(bn) not in cand_keys
    ]

    # Strip temporary negative IDs from all candidate notifications before returning
    clean_notifications = [
        n.model_copy(update={"affected_session_ids": [sid for sid in n.affected_session_ids if sid > 0]})
        for n in cand_report.notifications
    ]

    hard_errors = list(newly_introduced_conflicts)
    if locked_violation_msg:
        lock_notif = ValidationNotification(
            id="RED_LOCKED_VIOLATION",
            severity="RED",
            rule_code="LOCKED_SESSION_MOVED",
            title="Locked block protected",
            explanation=locked_violation_msg,
            suggested_fix="Unlock this block first before moving or modifying it.",
        )
        hard_errors.insert(0, lock_notif)
        newly_introduced_conflicts.insert(0, lock_notif)
        clean_notifications.insert(0, lock_notif)

    # Identify newly introduced warnings compared to baseline
    base_warn_keys = {(n.rule_code, n.division_name, n.day_of_week, n.faculty_code) for n in base_report.notifications if n.severity == "YELLOW"}
    all_warnings = [n for n in clean_notifications if n.severity == "YELLOW"]
    new_warnings = [
        n for n in all_warnings
        if (n.rule_code, n.division_name, n.day_of_week, n.faculty_code) not in base_warn_keys
    ]

    affected_ids = sorted({
        sid for n in (hard_errors or new_warnings or resolved_conflicts) for sid in n.affected_session_ids if sid > 0
    })

    if hard_errors:
        status = "RED"
        allowed = False
        health = "INVALID"
        summary = hard_errors[0].explanation
    elif new_warnings:
        status = "YELLOW"
        allowed = True
        health = "INVALID" if pre_existing_conflicts else "WARNINGS"
        if resolved_conflicts:
            summary = f"Resolved {len(resolved_conflicts)} conflict(s); note: {new_warnings[0].explanation}"
        else:
            summary = new_warnings[0].explanation
    else:
        status = "GREEN"
        allowed = True
        health = "INVALID" if pre_existing_conflicts else ("WARNINGS" if all_warnings else "VALID")
        if resolved_conflicts:
            rem_txt = f" ({len(pre_existing_conflicts)} unrelated pre-existing conflict(s) remain)" if pre_existing_conflicts else " — zero hard conflicts remain."
            summary = f"Resolved {len(resolved_conflicts)} conflict(s){rem_txt}"
        elif pre_existing_conflicts:
            base_ctx = f"Valid change — {summary_context}" if summary_context else "Valid change"
            summary = f"{base_ctx} (no newly introduced conflicts; {len(pre_existing_conflicts)} pre-existing conflict(s) remain)."
        else:
            summary = f"Valid allocation — {summary_context}" if summary_context else "Valid allocation — zero hard conflicts."
        clean_notifications.insert(
            0,
            ValidationNotification(
                id="GREEN_VALID_ALLOCATION",
                severity="GREEN",
                rule_code="VALID_ALLOCATION",
                title="Resolved conflict" if resolved_conflicts else "Valid allocation",
                explanation=summary,
            ),
        )

    return MoveValidationResult(
        status=status,
        allowed=allowed,
        health=health,
        summary_message=summary,
        notifications=clean_notifications,
        hard_errors=hard_errors,
        warnings=all_warnings,
        affected_session_ids=affected_ids,
        pre_existing_conflicts=pre_existing_conflicts,
        newly_introduced_conflicts=newly_introduced_conflicts,
        resolved_conflicts=resolved_conflicts,
    )


def compute_division_weekly_summary(
    solver_input: SolverInput,
    sessions: list[SolverSessionSnapshot],
    unscheduled: list[SolverUnscheduledItem],
) -> list[DivisionWeeklySummary]:
    """Produce per-division practical-day vs theory-day balance, gaps, and feasibility explanation."""
    unsched_by_div: dict[str, int] = defaultdict(int)
    for u in unscheduled:
        unsched_by_div[u.division_name] += u.remaining_hours

    summaries: list[DivisionWeeklySummary] = []
    for div in solver_input.divisions:
        div_sessions = [s for s in sessions if s.division_id == div.id]
        daily_occ: dict[str, int] = {}
        daily_th: dict[str, int] = {}
        daily_pr: dict[str, int] = {}
        daily_pr_slots: dict[str, int] = {}
        daily_gaps: dict[str, int] = {}
        prac_days = 0
        theory_days = 0
        mixed_days = 0
        morning_p1_p2_prac_days = 0
        prac_day_names: list[str] = []
        theory_day_names: list[str] = []
        lecture_morning_days: list[str] = []
        morning_prac_days: list[str] = []
        total_prac_h = 0
        total_th_h = 0

        for d_idx, d_name in enumerate(DAY_SHORT_NAMES):
            th_p: set[int] = set()
            pr_p: set[int] = set()
            pr_units: set[tuple] = set()
            for s in div_sessions:
                if s.day_of_week != d_idx:
                    continue
                if s.practical_group_id is not None or s.session_type == "PRACTICAL":
                    pr_units.add(_prac_unit_key(s))
                for p in _covered_periods(s):
                    if s.practical_group_id is not None or s.session_type == "PRACTICAL":
                        pr_p.add(p)
                    else:
                        th_p.add(p)
            occ_p = th_p | pr_p
            daily_th[d_name] = len(th_p)
            daily_pr[d_name] = len(pr_p)
            daily_pr_slots[d_name] = len(pr_units)
            daily_occ[d_name] = len(occ_p)
            total_prac_h += len(pr_p)
            total_th_h += len(th_p)

            if occ_p:
                span = max(occ_p) - min(occ_p) + 1
                daily_gaps[d_name] = max(0, span - len(occ_p))
            else:
                daily_gaps[d_name] = 0

            if 1 in pr_p or 2 in pr_p:
                morning_p1_p2_prac_days += 1
                morning_prac_days.append(d_name)
            elif 1 in th_p and 2 in th_p:
                lecture_morning_days.append(d_name)

            if pr_p and len(pr_p) >= len(th_p):
                prac_days += 1
                prac_day_names.append(d_name)
            elif pr_p:
                mixed_days += 1
                prac_day_names.append(f"{d_name} (mixed)")
            elif th_p:
                theory_days += 1
                theory_day_names.append(d_name)

        total_days_with_prac = prac_days + mixed_days
        max_daily_pr_slots = max(daily_pr_slots.values()) if daily_pr_slots else 0
        target_achieved = (
            max_daily_pr_slots <= solver_input.config.max_practical_blocks_per_day_per_div
            and len(lecture_morning_days) >= solver_input.config.min_lecture_only_mornings_per_div
            and len(morning_prac_days) <= 2
        )

        if target_achieved:
            note = (
                f"All Rules 1-3 passed: max {max_daily_pr_slots} practical slots/day (<=2); "
                f"{len(lecture_morning_days)} lecture-only mornings ({', '.join(lecture_morning_days)}); "
                f"morning practicals on {len(morning_prac_days)} day(s) ({', '.join(morning_prac_days) or 'None'})."
            )
        else:
            note = (
                f"Rule check: max_daily_pr_slots={max_daily_pr_slots}, "
                f"lecture_mornings={len(lecture_morning_days)} ({', '.join(lecture_morning_days)}), "
                f"morning_pracs={len(morning_prac_days)} ({', '.join(morning_prac_days)})."
            )

        summaries.append(
            DivisionWeeklySummary(
                division_id=div.id,
                division_name=div.name,
                practical_focused_days=prac_days,
                theory_focused_days=theory_days,
                mixed_days=mixed_days,
                practical_day_names=prac_day_names,
                theory_day_names=theory_day_names,
                lecture_only_mornings=len(lecture_morning_days),
                lecture_morning_day_names=lecture_morning_days,
                morning_practical_day_names=morning_prac_days,
                max_daily_practical_slots=max_daily_pr_slots,
                daily_practical_slots=daily_pr_slots,
                practical_hours_scheduled=total_prac_h,
                theory_hours_scheduled=total_th_h,
                daily_occupied_periods=daily_occ,
                daily_theory_periods=daily_th,
                daily_practical_periods=daily_pr,
                daily_gap_periods=daily_gaps,
                morning_p1_p2_practical_days=morning_p1_p2_prac_days,
                unscheduled_hours=unsched_by_div.get(div.name, 0),
                preferred_two_day_achieved=target_achieved,
                practical_distribution_note=note,
            )
        )
    return summaries
