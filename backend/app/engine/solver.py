"""OR-Tools CP-SAT scheduling engine for V2 with strict academic constraints."""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.core.config import settings
from app.engine.contracts import (
    EngineInput,
    EngineLoadItem,
    EngineOutput,
    EngineSessionSnapshot,
    UnscheduledItem,
)

PRACTICAL_TYPES = {"PRACTICAL", "TUTORIAL"}


@dataclass
class _Task:
    idx: int
    load: EngineLoadItem
    duration: int
    group_id: int | None
    sync_group_id: str | None
    candidate_rooms: list[int]


def _build_tasks(inp: EngineInput) -> list[_Task]:
    rooms_active = [r for r in inp.rooms if r.active]
    lab_ids = [r.id for r in rooms_active if r.room_type == "LAB"]
    classroom_ids = [r.id for r in rooms_active if r.room_type == "CLASSROOM"]
    all_room_ids = [r.id for r in rooms_active]
    div_by_id = {d.id: d for d in inp.divisions}

    # Subtract already locked hours per (load_id, group_id)
    locked_hours: dict[tuple[int, int | None], int] = defaultdict(int)
    for ls in inp.locked_sessions:
        if ls.load_id is not None:
            locked_hours[(ls.load_id, ls.practical_group_id)] += ls.duration_periods

    tasks: list[_Task] = []
    idx = 0
    for load in inp.loads:
        is_prac = load.session_type in PRACTICAL_TYPES
        block_size = max(1, load.block_size if is_prac else 1)

        if is_prac and load.group_ids:
            group_targets: list[int | None] = list(load.group_ids)
        else:
            group_targets = [None]

        # Candidate rooms: labs first for practicals (plus classrooms as valid fallback), home classroom first for theory
        if load.preferred_room_id and load.preferred_room_id in all_room_ids:
            cand_rooms = [load.preferred_room_id] + [rid for rid in all_room_ids if rid != load.preferred_room_id]
        elif is_prac:
            cand_rooms = lab_ids + classroom_ids if (lab_ids or classroom_ids) else all_room_ids
        else:
            home_id = div_by_id[load.division_id].home_room_id if load.division_id in div_by_id else None
            if home_id and home_id in all_room_ids:
                cand_rooms = [home_id] + [rid for rid in classroom_ids if rid != home_id]
            else:
                cand_rooms = classroom_ids or all_room_ids

        if not cand_rooms:
            continue

        # Determine blocks needed per group
        sync_tag = f"sync-{load.load_id}-{uuid.uuid4().hex[:6]}" if (is_prac and len(group_targets) > 1 and load.batch_scheduling_mode == "COORDINATED") else None

        for gid in group_targets:
            remaining = max(0, load.weekly_hours - locked_hours[(load.load_id, gid)])
            while remaining > 0:
                dur = min(block_size, remaining)
                tasks.append(
                    _Task(
                        idx=idx,
                        load=load,
                        duration=dur,
                        group_id=gid,
                        sync_group_id=sync_tag,
                        candidate_rooms=cand_rooms,
                    )
                )
                idx += 1
                remaining -= dur

    return tasks


def solve_timetable(inp: EngineInput) -> EngineOutput:
    """Solve the timetable using OR-Tools CP-SAT with a hard 20s free-tier cap."""
    t0 = time.perf_counter()
    cfg = inp.config
    days = list(range(cfg.days_count))
    periods = sorted(cfg.schedulable_periods)
    period_set = set(periods)

    tasks = _build_tasks(inp)
    if not tasks:
        return EngineOutput(
            feasible=True,
            status_label="OPTIMAL",
            solve_time_ms=int((time.perf_counter() - t0) * 1000),
            sessions=list(inp.locked_sessions),
            unscheduled=[],
        )

    model = cp_model.CpModel()
    fac_by_id = {f.id: f for f in inp.faculty}
    room_by_id = {r.id: r for r in inp.rooms}
    div_by_id = {d.id: d for d in inp.divisions}

    # Track locked occupancy
    locked_div_whole: set[tuple[int, int, int]] = set()
    locked_div_batch: set[tuple[int, int | None, int, int]] = set()
    locked_room: set[tuple[int, int, int]] = set()
    locked_fac: set[tuple[int, int, int]] = set()
    locked_prac_slots_by_div_day: dict[tuple[int, int], int] = defaultdict(int)
    locked_prac_mornings_by_div_day: set[tuple[int, int]] = set()

    for ls in inp.locked_sessions:
        for offset in range(ls.duration_periods):
            p = ls.start_period + offset
            if ls.room_id is not None:
                locked_room.add((ls.room_id, ls.day_of_week, p))
            if ls.faculty_id is not None and not ls.faculty_is_external:
                locked_fac.add((ls.faculty_id, ls.day_of_week, p))
            if ls.practical_group_id is None:
                locked_div_whole.add((ls.division_id, ls.day_of_week, p))
            else:
                locked_div_batch.add((ls.division_id, ls.practical_group_id, ls.day_of_week, p))
            if ls.session_type in PRACTICAL_TYPES:
                locked_prac_slots_by_div_day[(ls.division_id, ls.day_of_week)] += 1
                if p in (1, 2):
                    locked_prac_mornings_by_div_day.add((ls.division_id, ls.day_of_week))

    # Decision variables: x[task_idx][(d, p, r)] = BoolVar
    task_vars: dict[int, dict[tuple[int, int, int], cp_model.IntVar]] = defaultdict(dict)
    # Coverage trackers by (d, p)
    room_occ: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    fac_occ: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_whole_occ: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_batch_occ: dict[tuple[int, int | None, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_any_prac_occ: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_lec_occ: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)

    objective_terms: list = []

    for task in tasks:
        load = task.load
        is_prac = load.session_type in PRACTICAL_TYPES
        fac = fac_by_id.get(load.faculty_id) if load.faculty_id else None
        is_external = load.faculty_is_external or (fac.is_external if fac else True)

        for d in days:
            if fac and not is_external and d in fac.unavailable_days:
                continue
            for p in periods:
                span = [p + off for off in range(task.duration)]
                if not all(sp in period_set for sp in span):
                    continue
                # Avoid spanning across lunch/long breaks (between P2 and P3, or P4 and P5) for multi-period blocks
                if task.duration > 1 and ((2 in span and 3 in span) or (4 in span and 5 in span)):
                    continue

                if fac and not is_external and any((d, sp) in fac.blocked_slots for sp in span):
                    continue
                if any((load.division_id, d, sp) in locked_div_whole for sp in span):
                    continue
                if task.group_id is None and any(
                    any((load.division_id, gid, d, sp) in locked_div_batch for gid in div_by_id[load.division_id].batch_ids)
                    for sp in span
                ):
                    continue
                if task.group_id is not None and any((load.division_id, task.group_id, d, sp) in locked_div_batch for sp in span):
                    continue
                if fac and not is_external and any((fac.id, d, sp) in locked_fac for sp in span):
                    continue

                for rid in task.candidate_rooms:
                    if any((rid, d, sp) in locked_room for sp in span):
                        continue
                    var = model.NewBoolVar(f"x_t{task.idx}_d{d}_p{p}_r{rid}")
                    task_vars[task.idx][(d, p, rid)] = var

                    # Soft preferences: home classroom for theory, lab for practical, earlier periods
                    if not is_prac and div_by_id[load.division_id].home_room_id == rid:
                        objective_terms.append(200 * var)
                    if is_prac and room_by_id[rid].room_type == "LAB":
                        objective_terms.append(150 * var)
                    if load.preferred_room_id == rid:
                        objective_terms.append(300 * var)
                    objective_terms.append((100 - p * 10) * var)

                    for sp in span:
                        room_occ[(rid, d, sp)].append(var)
                        if fac and not is_external:
                            fac_occ[(fac.id, d, sp)].append(var)
                        if task.group_id is None:
                            div_whole_occ[(load.division_id, d, sp)].append(var)
                        else:
                            div_batch_occ[(load.division_id, task.group_id, d, sp)].append(var)
                        if is_prac:
                            div_any_prac_occ[(load.division_id, d, sp)].append(var)
                        elif load.session_type == "THEORY":
                            div_lec_occ[(load.division_id, d, sp)].append(var)

        # Each task can be scheduled at most once (softly maximize scheduled tasks; mandatory tasks heavily weighted)
        vars_list = list(task_vars[task.idx].values())
        if vars_list:
            model.Add(sum(vars_list) <= 1)
            weight = 10_000 if load.is_mandatory else 3_000
            objective_terms.append(weight * sum(vars_list))

    # Hard Clash Constraints
    for vars_list in room_occ.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    for vars_list in fac_occ.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    for vars_list in div_whole_occ.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    for vars_list in div_batch_occ.values():
        if len(vars_list) > 1:
            model.Add(sum(vars_list) <= 1)

    # Whole-class session cannot overlap with any batch session in the same division
    for (div_id, d, p), whole_vars in div_whole_occ.items():
        div = div_by_id.get(div_id)
        if not div:
            continue
        for gid in div.batch_ids:
            b_vars = div_batch_occ.get((div_id, gid, d, p))
            if b_vars:
                model.Add(sum(whole_vars) + sum(b_vars) <= 1)

    # Academic Constraints per Division:
    # 1. Max 2 practical slots/day per division
    # 2. Min 3 lecture-only mornings (P1 and P2 non-practical; both lectures when load permits)
    for div in inp.divisions:
        lec_only_morning_flags: list[cp_model.IntVar] = []
        total_theory_tasks = sum(
            1 for t in tasks if t.load.division_id == div.id and t.load.session_type == "THEORY"
        )
        for d in days:
            # Max 2 practical slots/day
            day_prac_indicators: list[cp_model.IntVar] = []
            for p in periods:
                p_vars = div_any_prac_occ.get((div.id, d, p), [])
                if p_vars:
                    ind = model.NewBoolVar(f"prac_d{div.id}_day{d}_p{p}")
                    model.Add(sum(p_vars) >= ind)
                    model.Add(sum(p_vars) <= len(p_vars) * ind)
                    day_prac_indicators.append(ind)
            locked_p = locked_prac_slots_by_div_day[(div.id, d)]
            if day_prac_indicators:
                model.Add(sum(day_prac_indicators) + locked_p <= cfg.max_practicals_per_day)

            # Lecture-only morning check (P1 and P2 have no practicals)
            morn_prac_vars = div_any_prac_occ.get((div.id, d, 1), []) + div_any_prac_occ.get((div.id, d, 2), [])
            morn_lec_p1 = div_lec_occ.get((div.id, d, 1), [])
            morn_lec_p2 = div_lec_occ.get((div.id, d, 2), [])
            if (div.id, d) not in locked_prac_mornings_by_div_day:
                is_lec_morn = model.NewBoolVar(f"lec_morn_d{div.id}_day{d}")
                if morn_prac_vars:
                    model.Add(sum(morn_prac_vars) == 0).OnlyEnforceIf(is_lec_morn)
                if total_theory_tasks >= 6 and morn_lec_p1 and morn_lec_p2:
                    model.Add(sum(morn_lec_p1) >= 1).OnlyEnforceIf(is_lec_morn)
                    model.Add(sum(morn_lec_p2) >= 1).OnlyEnforceIf(is_lec_morn)
                lec_only_morning_flags.append(is_lec_morn)

        if len(lec_only_morning_flags) >= cfg.min_lecture_only_mornings and total_theory_tasks >= 6:
            model.Add(sum(lec_only_morning_flags) >= cfg.min_lecture_only_mornings)

    if objective_terms:
        model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    capped_time = min(float(cfg.max_time_seconds), float(settings.SOLVER_MAX_TIME_SECONDS), 20.0)
    solver.parameters.max_time_in_seconds = capped_time
    solver.parameters.random_seed = cfg.random_seed
    solver.parameters.num_search_workers = cfg.num_workers

    status_code = solver.Solve(model)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    sessions = list(inp.locked_sessions)
    unscheduled: list[UnscheduledItem] = []

    if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for task in tasks:
            chosen = None
            for (d, p, rid), var in task_vars[task.idx].items():
                if solver.Value(var) == 1:
                    chosen = (d, p, rid)
                    break
            if chosen:
                d, p, rid = chosen
                room = room_by_id[rid]
                sessions.append(
                    EngineSessionSnapshot(
                        load_id=task.load.load_id,
                        division_id=task.load.division_id,
                        subject_id=task.load.subject_id,
                        subject_short_name=task.load.subject_short_name,
                        faculty_id=task.load.faculty_id,
                        faculty_code=task.load.faculty_code,
                        faculty_is_external=task.load.faculty_is_external,
                        room_id=rid,
                        room_code=room.code,
                        practical_group_id=task.group_id,
                        day_of_week=d,
                        start_period=p,
                        duration_periods=task.duration,
                        session_type=task.load.session_type,
                        is_locked=False,
                        sync_group_id=task.sync_group_id,
                    )
                )
            else:
                unscheduled.append(
                    UnscheduledItem(
                        load_id=task.load.load_id,
                        division_id=task.load.division_id,
                        subject_short_name=task.load.subject_short_name,
                        session_type=task.load.session_type,
                        missing_hours=task.duration,
                        reason="No conflict-free slot available within constraints",
                    )
                )
        return EngineOutput(
            feasible=True,
            status_label="OPTIMAL" if status_code == cp_model.OPTIMAL else "FEASIBLE",
            solve_time_ms=elapsed_ms,
            sessions=sessions,
            unscheduled=unscheduled,
        )

    return EngineOutput(
        feasible=False,
        status_label="INFEASIBLE",
        solve_time_ms=elapsed_ms,
        sessions=sessions,
        unscheduled=[
            UnscheduledItem(
                load_id=t.load.load_id,
                division_id=t.load.division_id,
                subject_short_name=t.load.subject_short_name,
                session_type=t.load.session_type,
                missing_hours=t.duration,
                reason="Model infeasible",
            )
            for t in tasks
        ],
    )
