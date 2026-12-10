"""Pure OR-Tools CP-SAT departmental timetable solver (JSON-in / JSON-out)."""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.engine.contracts import (
    CascadeAlternative,
    SessionDiffItem,
    SolverInput,
    SolverOutput,
    SolverSessionSnapshot,
    SolverTaskRequirement,
    SolverUnscheduledItem,
)
from app.engine.validator import (
    compute_division_weekly_summary,
    compute_occupancy_metrics,
    evaluate_move_impact,
    validate_schedule,
)

DAY_LABELS = ["MON", "TUE", "WED", "THU", "FRI"]


@dataclass
class _AtomicTask:
    task_idx: int
    req: SolverTaskRequirement
    group_id: int | None
    group_name: str | None
    duration: int
    tier: int
    locked_session: SolverSessionSnapshot | None = None


def _expand_tasks(solver_input: SolverInput) -> list[_AtomicTask]:
    groups_by_id = {g.id: g for g in solver_input.groups}
    frozen_divs = set(solver_input.frozen_division_ids)
    locked_by_key: dict[tuple[int, int | None], list[SolverSessionSnapshot]] = defaultdict(list)
    for ls in solver_input.locked_sessions:
        if ls.requirement_id is not None:
            locked_by_key[(ls.requirement_id, ls.practical_group_id)].append(ls)

    tasks: list[_AtomicTask] = []
    idx = 0
    for req in solver_input.requirements:
        if req.is_excluded or req.division_id is None or req.weekly_hours <= 0:
            continue

        target_groups: list[int | None] = list(req.group_ids) if req.group_ids else [None]
        for gid in target_groups:
            gname = groups_by_id[gid].name if gid is not None and gid in groups_by_id else None
            locked_pool = list(locked_by_key.get((req.requirement_id, gid), []))
            total_hrs = req.weekly_hours
            syl_hrs = req.syllabus_hours if (req.syllabus_hours is not None and req.session_type == "THEORY") else total_hrs
            assigned_hrs = 0

            # Emit locked/pinned sessions first (preserving split 1+1 durations when locked)
            for ls in locked_pool:
                if assigned_hrs >= total_hrs:
                    break
                tier = req.priority_tier if assigned_hrs < syl_hrs else 3
                tasks.append(
                    _AtomicTask(
                        task_idx=idx,
                        req=req,
                        group_id=gid,
                        group_name=gname,
                        duration=ls.duration_periods,
                        tier=tier,
                        locked_session=ls,
                    )
                )
                assigned_hrs += ls.duration_periods
                idx += 1

            # Emit remaining unlocked sessions unless division is frozen in Stage 1 scoped regeneration
            if req.division_id not in frozen_divs:
                rem_hrs = max(0, total_hrs - assigned_hrs)
                rem_count = rem_hrs // req.block_size
                for _ in range(rem_count):
                    tier = req.priority_tier if assigned_hrs < syl_hrs else 3
                    tasks.append(
                        _AtomicTask(
                            task_idx=idx,
                            req=req,
                            group_id=gid,
                            group_name=gname,
                            duration=req.block_size,
                            tier=tier,
                            locked_session=None,
                        )
                    )
                    assigned_hrs += req.block_size
                    idx += 1
    return tasks


def _build_baseline_lookup(
    baseline: list[SolverSessionSnapshot],
) -> dict[tuple[int, int | None], list[SolverSessionSnapshot]]:
    lookup: dict[tuple[int, int | None], list[SolverSessionSnapshot]] = defaultdict(list)
    for s in baseline:
        if s.requirement_id is not None:
            lookup[(s.requirement_id, s.practical_group_id)].append(s)
    return lookup


def _compute_diff(
    baseline: list[SolverSessionSnapshot],
    current: list[SolverSessionSnapshot],
) -> list[SessionDiffItem]:
    if not baseline:
        return []
    base_map: dict[tuple[int | None, int | None], list[SolverSessionSnapshot]] = defaultdict(list)
    curr_map: dict[tuple[int | None, int | None], list[SolverSessionSnapshot]] = defaultdict(list)
    for b in baseline:
        base_map[(b.requirement_id, b.practical_group_id)].append(b)
    for c in current:
        curr_map[(c.requirement_id, c.practical_group_id)].append(c)

    diffs: list[SessionDiffItem] = []
    all_keys = set(base_map.keys()) | set(curr_map.keys())
    for key in sorted(all_keys, key=lambda k: (k[0] or 0, k[1] or 0)):
        blist = sorted(base_map.get(key, []), key=lambda s: (s.day_of_week, s.start_period))
        clist = sorted(curr_map.get(key, []), key=lambda s: (s.day_of_week, s.start_period))
        paired = min(len(blist), len(clist))
        for i in range(paired):
            b, c = blist[i], clist[i]
            b_slot = f"{DAY_LABELS[b.day_of_week]} P{b.start_period} ({b.room_code})"
            c_slot = f"{DAY_LABELS[c.day_of_week]} P{c.start_period} ({c.room_code})"
            if (b.day_of_week, b.start_period, b.room_id) != (c.day_of_week, c.start_period, c.room_id):
                diffs.append(
                    SessionDiffItem(
                        change_type="MOVED",
                        subject_name=c.subject_name,
                        division_name=c.division_name,
                        practical_group_name=c.practical_group_name,
                        faculty_display=c.display_faculty_code,
                        from_slot=b_slot,
                        to_slot=c_slot,
                    )
                )
        for b in blist[paired:]:
            diffs.append(
                SessionDiffItem(
                    change_type="REMOVED",
                    subject_name=b.subject_name,
                    division_name=b.division_name,
                    practical_group_name=b.practical_group_name,
                    faculty_display=b.display_faculty_code,
                    from_slot=f"{DAY_LABELS[b.day_of_week]} P{b.start_period} ({b.room_code})",
                )
            )
        for c in clist[paired:]:
            diffs.append(
                SessionDiffItem(
                    change_type="ADDED",
                    subject_name=c.subject_name,
                    division_name=c.division_name,
                    practical_group_name=c.practical_group_name,
                    faculty_display=c.display_faculty_code,
                    to_slot=f"{DAY_LABELS[c.day_of_week]} P{c.start_period} ({c.room_code})",
                )
            )
    return diffs


def solve_timetable(solver_input: SolverInput) -> SolverOutput:
    """Solve departmental timetable using OR-Tools CP-SAT with elastic tier priorities."""
    t_start = time.perf_counter()
    model = cp_model.CpModel()

    rooms_by_id = {r.id: r for r in solver_input.rooms}
    divs_by_id = {d.id: d for d in solver_input.divisions}
    groups_by_id = {g.id: g for g in solver_input.groups}
    fac_by_id = {f.id: f for f in solver_input.faculty}

    classrooms = [r for r in solver_input.rooms if r.room_type == "CLASSROOM"]
    labs = [r for r in solver_input.rooms if r.room_type == "LAB"]
    other_rooms = [r for r in solver_input.rooms if r.room_type not in ("CLASSROOM", "LAB")]

    pref_ranks: dict[tuple[int, int], int] = {}
    allowed_labs_by_subj: dict[int, set[int]] = defaultdict(set)
    for pref in solver_input.room_preferences:
        pref_ranks[(pref.subject_id, pref.room_id)] = pref.priority_rank
        allowed_labs_by_subj[pref.subject_id].add(pref.room_id)

    blocked_slots: set[tuple[int, int, int]] = set()
    blocked_room_slots: set[tuple[int, int, int]] = set(solver_input.blocked_room_slots)
    unavailable_days: set[tuple[int, int]] = set()
    external_hours_by_fac: dict[int, int] = defaultdict(int)
    for fac in solver_input.faculty:
        for comm in fac.commitments:
            if comm.commitment_type == "BLOCKED_SLOT" and comm.day_of_week is not None and comm.period_no is not None:
                blocked_slots.add((fac.id, comm.day_of_week, comm.period_no))
            elif comm.commitment_type == "UNAVAILABLE_DAY" and comm.day_of_week is not None:
                unavailable_days.add((fac.id, comm.day_of_week))
            elif comm.commitment_type == "EXTERNAL_HOURS":
                external_hours_by_fac[fac.id] += comm.weekly_hours

    tasks = _expand_tasks(solver_input)
    baseline_lookup = _build_baseline_lookup(solver_input.baseline_sessions)
    soft_pin_lookup = _build_baseline_lookup(solver_input.soft_pinned_sessions)

    # Candidate decision variables x[task_idx, day, start_period, room_id]
    task_vars: dict[int, dict[tuple[int, int, int], cp_model.IntVar]] = defaultdict(dict)
    task_scheduled: dict[int, cp_model.IntVar] = {}

    faculty_covers: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    room_covers: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_whole_covers: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_group_covers: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_any_group_covers: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_req_day_vars: dict[tuple[int, int, int | None, int], list[cp_model.IntVar]] = defaultdict(list)

    # Compute division capacity pressure so divisions fitting inside <=30 P1-P6 slots never lose
    # capacity to overflowing (>30h) divisions' optional/marginal sessions
    div_completable: dict[int, bool] = {}
    for dv in solver_input.divisions:
        w_hrs = sum(
            r.weekly_hours
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and not r.group_ids
        )
        g_totals = [
            sum(
                r.weekly_hours
                for r in solver_input.requirements
                if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and gid in r.group_ids
            )
            for gid in dv.group_ids
        ]
        ungrouped_pr = sum(
            r.weekly_hours
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and r.session_type == "PRACTICAL" and not r.group_ids
        )
        eff_pr = max(g_totals, default=0) + ungrouped_pr
        # If BE-style >3 subjects across 3 batches, batch-slots = ceil(sum / n_batches) aligned to 2h blocks
        tot_batch_pr = sum(g_totals)
        if dv.group_ids and tot_batch_pr > len(dv.group_ids) * eff_pr:
            eff_pr = (tot_batch_pr + len(dv.group_ids) - 1) // len(dv.group_ids)
        # Note: for BE (14 TH + 8 PR = 22), TE-A/B (30 <= 30), SE-A (33 > 30), SE-B (34 > 30)
        tot_subj_pr = sum(
            r.weekly_hours * max(1, len(r.group_ids))
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and r.session_type == "PRACTICAL"
        )
        approx_windows_hrs = max(eff_pr, (tot_subj_pr + max(1, len(dv.group_ids)) - 1) // max(1, len(dv.group_ids)))
        if not dv.group_ids:
            approx_windows_hrs = tot_subj_pr
        div_completable[dv.id] = (w_hrs + approx_windows_hrs) <= 30

    objective_terms: list[cp_model.LinearExpr] = []
    # Strictly ordered tiers: Tier 1 (10M) > Tier 2 (1M) > Tier 3 (200k) > layout preferences (<= 80k)
    tier_weights = {1: 10_000_000, 2: 1_000_000, 3: 200_000}

    for task in tasks:
        req = task.req
        eff_faculty_id = (
            task.locked_session.faculty_id
            if (task.locked_session and task.locked_session.faculty_id is not None)
            else req.faculty_id
        )
        eff_secondary_id = (
            task.locked_session.secondary_faculty_id
            if task.locked_session is not None
            else req.secondary_faculty_id
        )
        sched_var = model.NewBoolVar(f"sched_t{task.task_idx}")
        task_scheduled[task.task_idx] = sched_var

        if task.locked_session is not None:
            ls = task.locked_session
            model.Add(sched_var == 1)
            candidate_days = [ls.day_of_week]
            candidate_starts = [ls.start_period]
            candidate_rooms = [rooms_by_id[ls.room_id]] if ls.room_id in rooms_by_id else []
        else:
            candidate_days = list(range(5))
            candidate_starts = [1, 3, 5] if task.duration == 2 else [1, 2, 3, 4, 5, 6]
            home_room_id = divs_by_id[req.division_id].home_classroom_id if req.division_id in divs_by_id else None
            if req.session_type == "PRACTICAL":
                allowed_ids = allowed_labs_by_subj.get(req.subject_id)
                pref_labs = [r for r in labs if not allowed_ids or r.id in allowed_ids]
                if solver_input.config.enforce_lab_only_practical:
                    candidate_rooms = pref_labs
                else:
                    extra_labs = [r for r in labs if r not in pref_labs]
                    candidate_rooms = pref_labs + extra_labs + classrooms + other_rooms
            elif home_room_id is not None and home_room_id in rooms_by_id:
                candidate_rooms = [rooms_by_id[home_room_id]]
            else:
                candidate_rooms = list(classrooms) + list(other_rooms)

        # Enforce explicit room capacity only if both capacity and attendance_count are set
        if task.locked_session is None and req.attendance_count is not None:
            candidate_rooms = [
                r for r in candidate_rooms if r.capacity is None or r.capacity >= req.attendance_count
            ]

        base_matches = baseline_lookup.get((req.requirement_id, task.group_id), [])
        soft_pin_matches = soft_pin_lookup.get((req.requirement_id, task.group_id), [])
        home_room_id = divs_by_id[req.division_id].home_classroom_id if req.division_id in divs_by_id else None

        vars_for_task: list[cp_model.IntVar] = []
        for d in candidate_days:
            if eff_faculty_id is not None and (eff_faculty_id, d) in unavailable_days:
                continue
            if eff_secondary_id and (eff_secondary_id, d) in unavailable_days:
                continue
            for p in candidate_starts:
                periods = [p + off for off in range(task.duration)]
                if eff_faculty_id is not None and any((eff_faculty_id, d, pp) in blocked_slots for pp in periods):
                    continue
                if eff_secondary_id and any((eff_secondary_id, d, pp) in blocked_slots for pp in periods):
                    continue
                for r in candidate_rooms:
                    if task.locked_session is None and any((r.id, d, pp) in blocked_room_slots for pp in periods):
                        continue
                    v = model.NewBoolVar(f"x_t{task.task_idx}_d{d}_p{p}_r{r.id}")
                    task_vars[task.task_idx][(d, p, r.id)] = v
                    vars_for_task.append(v)

                    for pp in periods:
                        if eff_faculty_id is not None:
                            faculty_covers[(eff_faculty_id, d, pp)].append(v)
                        if eff_secondary_id:
                            faculty_covers[(eff_secondary_id, d, pp)].append(v)
                        room_covers[(r.id, d, pp)].append(v)
                        if task.group_id is None:
                            div_whole_covers[(req.division_id, d, pp)].append(v)
                        else:
                            div_group_covers[(req.division_id, task.group_id, d, pp)].append(v)
                            div_any_group_covers[(req.division_id, d, pp)].append(v)

                    div_req_day_vars[(req.requirement_id, task.group_id, d)].append(v)

                    # Soft affinity weights (small compared to tier completion weights)
                    soft_score = 0
                    if req.preferred_periods and any(pp in req.preferred_periods for pp in periods):
                        soft_score += 350
                    if req.session_type != "PRACTICAL" and home_room_id == r.id:
                        soft_score += 200
                    elif req.session_type == "PRACTICAL":
                        if r.room_type == "LAB":
                            soft_score += 800
                        rank = pref_ranks.get((req.subject_id, r.id))
                        if rank is not None:
                            soft_score += max(20, 140 - 25 * rank)

                    # Strong preservation of unrelated class sessions in scoped regeneration fallback
                    for sp in soft_pin_matches:
                        if sp.day_of_week == d and sp.start_period == p and sp.room_id == r.id:
                            soft_score += 250_000
                            break
                        if sp.day_of_week == d and sp.start_period == p:
                            soft_score += 180_000
                            break

                    # Minimal perturbation vs baseline version
                    for bm in base_matches:
                        if bm.day_of_week == d and bm.start_period == p and bm.room_id == r.id:
                            soft_score += solver_input.config.perturbation_penalty
                            break
                        if bm.day_of_week == d and bm.start_period == p:
                            soft_score += int(solver_input.config.perturbation_penalty * 0.7)
                            break

                    if soft_score > 0:
                        objective_terms.append(soft_score * v)

        if vars_for_task:
            model.Add(sum(vars_for_task) == sched_var)
        else:
            model.Add(sched_var == 0)

        tier_reward = tier_weights.get(task.tier, 200_000)
        if req.division_id is not None and div_completable.get(req.division_id, False):
            tier_reward += 2_000_000
        if req.session_type == "PRACTICAL":
            # Practical labs have tightest 7-lab resource contention and must schedule before overflow lectures across all tiers
            tier_reward += 15_000_000
        objective_terms.append(tier_reward * sched_var)

    # Hard Constraint 1: Faculty non-overlap + external hours cap
    for (fid, d, p), vlist in faculty_covers.items():
        if len(vlist) > 1:
            model.Add(sum(vlist) <= 1)

    for fac in solver_input.faculty:
        ext = external_hours_by_fac.get(fac.id, 0)
        if ext > 0:
            all_fac_slots = []
            for d in range(5):
                for p in range(1, 7):
                    vlist = faculty_covers.get((fac.id, d, p), [])
                    if vlist:
                        slot_var = model.NewBoolVar(f"fbusy_{fac.id}_{d}_{p}")
                        model.AddMaxEquality(slot_var, vlist)
                        all_fac_slots.append(slot_var)
            if all_fac_slots:
                model.Add(sum(all_fac_slots) <= max(0, 30 - ext))

    # Hard Constraint 2: Room non-overlap
    for (_, _, _), vlist in room_covers.items():
        if len(vlist) > 1:
            model.Add(sum(vlist) <= 1)

    # Hard Constraint 3: Whole division vs groups + 2-hr practical window synchronization
    # + Priority 4 (approx. 2 separated practical-focused days) + Priority 5/6 (balanced theory & minimal gaps)
    for div in solver_input.divisions:
        has_op_groups = any(
            g.division_id == div.id and g.group_type == "OPERATIONAL_GROUP"
            for g in solver_input.groups
        )
        div_group_ids = [g.id for g in solver_input.groups if g.division_id == div.id]
        group_prac_totals = [
            sum(
                req.weekly_hours
                for req in solver_input.requirements
                if not req.is_excluded and req.division_id == div.id and gid in req.group_ids
            )
            for gid in div_group_ids
        ]
        equal_batch_loads = (
            not has_op_groups
            and len(div_group_ids) >= 2
            and len(set(group_prac_totals)) == 1
            and group_prac_totals[0] > 0
            and not solver_input.locked_sessions
        )
        div_whole_hours = sum(
            req.weekly_hours
            for req in solver_input.requirements
            if not req.is_excluded and req.division_id == div.id and not req.group_ids
        )

        div_prac_days: list[cp_model.IntVar] = []
        div_morning_pracs: list[cp_model.IntVar] = []
        div_lec_mornings: list[cp_model.IntVar] = []
        div_daily_loads: list[cp_model.IntVar] = []

        for d in range(5):
            day_prac_wins: list[cp_model.IntVar] = []
            block_prac_map: dict[int, cp_model.IntVar] = {}

            for p_start in (1, 3, 5):
                # Whole-class lectures at p_start and p_start+1
                w0 = div_whole_covers.get((div.id, d, p_start), [])
                w1 = div_whole_covers.get((div.id, d, p_start + 1), [])
                if len(w0) > 1:
                    model.Add(sum(w0) <= 1)
                if len(w1) > 1:
                    model.Add(sum(w1) <= 1)

                # Group tasks covering p_start or p_start+1 in this 2-hour block
                block_g_vars_map: dict[str, cp_model.IntVar] = {}
                for gid in div_group_ids:
                    g0 = div_group_covers.get((div.id, gid, d, p_start), [])
                    g1 = div_group_covers.get((div.id, gid, d, p_start + 1), [])
                    if len(g0) > 1:
                        model.Add(sum(g0) <= 1)
                    if len(g1) > 1:
                        model.Add(sum(g1) <= 1)
                    for gv in g0 + g1:
                        block_g_vars_map[gv.Name()] = gv
                block_g_vars = list(block_g_vars_map.values())

                if block_g_vars:
                    prac_win = model.NewBoolVar(f"pwin_{div.id}_{d}_{p_start}")
                    day_prac_wins.append(prac_win)
                    block_prac_map[p_start] = prac_win

                    # Whole-class lectures cannot coincide with a practical window
                    if w0:
                        model.Add(sum(w0) + prac_win <= 1)
                    if w1:
                        model.Add(sum(w1) + prac_win <= 1)

                    if has_op_groups:
                        # Combined BE operational groups do not overlap each other
                        model.Add(sum(block_g_vars) <= prac_win)
                        if p_start == 1:
                            objective_terms.append(-200 * prac_win)
                    else:
                        # Fixed-batch SE/TE divisions: group only runs if prac_win is active
                        for gid in div_group_ids:
                            g0 = div_group_covers.get((div.id, gid, d, p_start), [])
                            g1 = div_group_covers.get((div.id, gid, d, p_start + 1), [])
                            if g0:
                                model.Add(sum(g0) <= prac_win)
                            if g1:
                                model.Add(sum(g1) <= prac_win)
                        objective_terms.append(-200 * prac_win)
                        if equal_batch_loads:
                            # Equal batch counts require all batches in sync per practical window to fit 30 P1-P6 slots
                            model.Add(sum(block_g_vars) == len(div_group_ids) * prac_win)
                        elif len(div_group_ids) >= 2:
                            missing_batches = model.NewIntVar(0, len(div_group_ids), f"missb_{div.id}_{d}_{p_start}")
                            model.Add(missing_batches >= len(div_group_ids) * prac_win - sum(block_g_vars))
                            objective_terms.append(-80_000 * missing_batches)

            if solver_input.config.distribute_practicals and day_prac_wins:
                if solver_input.config.max_practical_blocks_per_day_per_div > 0:
                    model.Add(sum(day_prac_wins) <= solver_input.config.max_practical_blocks_per_day_per_div)

                is_prac_day = model.NewBoolVar(f"pracday_{div.id}_{d}")
                model.AddMaxEquality(is_prac_day, day_prac_wins)
                div_prac_days.append(is_prac_day)

                if 1 in block_prac_map:
                    div_morning_pracs.append(block_prac_map[1])

            # Track genuine lecture-only morning (P1 and P2 both occupied by whole-class lectures, 0 morning practical)
            w_p1 = div_whole_covers.get((div.id, d, 1), [])
            w_p2 = div_whole_covers.get((div.id, d, 2), [])
            lec_morning = model.NewBoolVar(f"lecmorn_{div.id}_{d}")
            if w_p1 and w_p2:
                model.Add(lec_morning <= sum(w_p1))
                model.Add(lec_morning <= sum(w_p2))
                if 1 in block_prac_map:
                    model.Add(lec_morning + block_prac_map[1] <= 1)
            else:
                model.Add(lec_morning == 0)
            div_lec_mornings.append(lec_morning)

            # Exact period occupancy (p=1..6) for daily workload balancing and zero-gap compaction
            # Only needed when division doesn't already fill all 30 slots (or has operational groups like BE)
            if has_op_groups:
                slot_busy_vars: list[cp_model.IntVar] = []
                for p in range(1, 7):
                    w_p = div_whole_covers.get((div.id, d, p), [])
                    blk_start = 1 if p <= 2 else (3 if p <= 4 else 5)
                    p_win = block_prac_map.get(blk_start)
                    sb = model.NewBoolVar(f"sbusy_{div.id}_{d}_{p}")
                    if w_p and p_win is not None:
                        model.Add(sb == sum(w_p) + p_win)
                    elif w_p:
                        model.Add(sb == sum(w_p))
                    elif p_win is not None:
                        model.Add(sb == p_win)
                    else:
                        model.Add(sb == 0)
                    slot_busy_vars.append(sb)

                day_load = model.NewIntVar(0, 6, f"dload_{div.id}_{d}")
                model.Add(day_load == sum(slot_busy_vars))
                div_daily_loads.append(day_load)

                # Penalize internal gaps between occupied periods on the same day
                has_earlier = [model.NewBoolVar(f"he_{div.id}_{d}_{p}") for p in range(6)]
                has_later = [model.NewBoolVar(f"hl_{div.id}_{d}_{p}") for p in range(6)]
                model.Add(has_earlier[0] == slot_busy_vars[0])
                model.Add(has_later[5] == slot_busy_vars[5])
                for idx_p in range(1, 6):
                    model.AddMaxEquality(has_earlier[idx_p], [has_earlier[idx_p - 1], slot_busy_vars[idx_p]])
                for idx_p in range(4, -1, -1):
                    model.AddMaxEquality(has_later[idx_p], [has_later[idx_p + 1], slot_busy_vars[idx_p]])
                for idx_p in range(1, 5):
                    gap_p = model.NewBoolVar(f"gap_{div.id}_{d}_{idx_p}")
                    model.Add(gap_p >= has_earlier[idx_p - 1] + has_later[idx_p + 1] - 1 - slot_busy_vars[idx_p])
                    objective_terms.append(-10_000 * gap_p)

        # Hard Rules 2 & 3: Minimum 3 compulsory lecture-only mornings; morning practicals only on <=2 remaining days
        if (
            solver_input.config.min_lecture_only_mornings_per_div > 0
            and div_whole_hours >= 2 * solver_input.config.min_lecture_only_mornings_per_div
        ):
            model.Add(sum(div_lec_mornings) >= solver_input.config.min_lecture_only_mornings_per_div)
            if div_morning_pracs:
                max_morn_prac_days = max(0, 5 - solver_input.config.min_lecture_only_mornings_per_div)
                model.Add(sum(div_morning_pracs) <= max_morn_prac_days)

        # Priority 4: Consolidate practicals onto minimal separated days within max-2/day hard cap
        if solver_input.config.distribute_practicals and div_prac_days:
            total_prac_days = model.NewIntVar(0, 5, f"totpracd_{div.id}")
            model.Add(total_prac_days == sum(div_prac_days))
            excess_prac_days = model.NewIntVar(0, 5, f"expracd_{div.id}")
            model.Add(excess_prac_days >= total_prac_days - solver_input.config.target_practical_days_per_div)
            objective_terms.append(-40_000 * excess_prac_days)
            objective_terms.append(-15_000 * total_prac_days)

            # Separate morning-practical days so the 2 permitted morning-PR days aren't back-to-back
            for idx_d in range(len(div_morning_pracs) - 1):
                adj_morn = model.NewBoolVar(f"adjmorn_{div.id}_{idx_d}")
                model.Add(adj_morn >= div_morning_pracs[idx_d] + div_morning_pracs[idx_d + 1] - 1)
                objective_terms.append(-5_000 * adj_morn)

        # Priority 5/6: Balance daily total load across Mon-Fri (prevents overloaded vs empty days)
        if div_daily_loads:
            max_load = model.NewIntVar(0, 6, f"maxld_{div.id}")
            min_load = model.NewIntVar(0, 6, f"minld_{div.id}")
            model.AddMaxEquality(max_load, div_daily_loads)
            model.AddMinEquality(min_load, div_daily_loads)
            objective_terms.append(-6_000 * (max_load - min_load))

    # Soft Constraint 4: Spread lectures of same requirement across distinct days (penalize >1 on same day)
    for (req_id, gid, d), vlist in div_req_day_vars.items():
        if len(vlist) > 1:
            same_day_excess = model.NewIntVar(0, len(vlist), f"sameday_{req_id}_{gid or 0}_{d}")
            model.Add(same_day_excess >= sum(vlist) - 1)
            objective_terms.append(-800 * same_day_excess)

    # Optimization V16.1: Laboratory Utilization & Even Spread Across Active Labs
    if solver_input.config.optimize_lab_utilization and labs:
        lab_occ_vars: list[cp_model.IntVar] = []
        for lb in labs:
            lb_periods: list[cp_model.IntVar] = []
            for d in range(5):
                for p in range(1, 7):
                    vlist = room_covers.get((lb.id, d, p), [])
                    if vlist:
                        lp_var = model.NewBoolVar(f"labocc_{lb.id}_{d}_{p}")
                        model.AddMaxEquality(lp_var, vlist)
                        lb_periods.append(lp_var)
            lb_total = model.NewIntVar(0, 30, f"labtot_{lb.id}")
            model.Add(lb_total == (sum(lb_periods) if lb_periods else 0))
            lab_occ_vars.append(lb_total)
        if len(lab_occ_vars) >= 2:
            max_lab = model.NewIntVar(0, 30, "max_lab_occ")
            min_lab = model.NewIntVar(0, 30, "min_lab_occ")
            model.AddMaxEquality(max_lab, lab_occ_vars)
            model.AddMinEquality(min_lab, lab_occ_vars)
            objective_terms.append(12_000 * min_lab)
            objective_terms.append(-15_000 * (max_lab - min_lab))

    # Optimization V16.2: Balance Faculty Daily Teaching Workload Across Mon-Fri
    if solver_input.config.balance_faculty_workload:
        for fac in solver_input.faculty:
            fac_days_vars: list[cp_model.IntVar] = []
            has_any = False
            for d in range(5):
                d_slots = []
                for p in range(1, 7):
                    vl = faculty_covers.get((fac.id, d, p), [])
                    if vl:
                        has_any = True
                        fb = model.NewBoolVar(f"fb_{fac.id}_{d}_{p}")
                        model.AddMaxEquality(fb, vl)
                        d_slots.append(fb)
                fl = model.NewIntVar(0, 6, f"fl_{fac.id}_{d}")
                model.Add(fl == (sum(d_slots) if d_slots else 0))
                fac_days_vars.append(fl)
            if has_any:
                f_max = model.NewIntVar(0, 6, f"fmax_{fac.id}")
                f_min = model.NewIntVar(0, 6, f"fmin_{fac.id}")
                model.AddMaxEquality(f_max, fac_days_vars)
                model.AddMinEquality(f_min, fac_days_vars)
                objective_terms.append(-3_500 * (f_max - f_min))

    model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.random_seed = solver_input.config.random_seed
    solver.parameters.max_time_in_seconds = min(float(solver_input.config.max_time_seconds), 20.0)
    solver.parameters.num_search_workers = solver_input.config.num_workers

    status_code = solver.Solve(model)
    elapsed_ms = int((time.perf_counter() - t_start) * 1000)

    sessions: list[SolverSessionSnapshot] = []
    scheduled_count_by_req_group: dict[tuple[int, int | None], int] = defaultdict(int)

    if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for task in tasks:
            req = task.req
            for (d, p, rid), var in task_vars[task.task_idx].items():
                if solver.Value(var) == 1:
                    room = rooms_by_id[rid]
                    div = divs_by_id[req.division_id]
                    sessions.append(
                        SolverSessionSnapshot(
                            session_id=task.locked_session.session_id if task.locked_session else None,
                            requirement_id=req.requirement_id,
                            faculty_id=(
                                task.locked_session.faculty_id
                                if (task.locked_session and task.locked_session.faculty_id is not None)
                                else req.faculty_id
                            ),
                            secondary_faculty_id=(
                                task.locked_session.secondary_faculty_id
                                if task.locked_session is not None
                                else req.secondary_faculty_id
                            ),
                            display_faculty_code=(
                                task.locked_session.display_faculty_code
                                if task.locked_session is not None
                                else req.display_faculty_code
                            ),
                            attribution_status=req.attribution_status,
                            subject_id=req.subject_id,
                            subject_name=req.subject_name,
                            subject_short_name=req.subject_short_name,
                            division_id=div.id,
                            division_name=div.name,
                            practical_group_id=task.group_id,
                            practical_group_name=task.group_name,
                            room_id=room.id,
                            room_code=room.code,
                            day_of_week=d,
                            start_period=p,
                            duration_periods=task.duration,
                            session_type=req.session_type,
                            is_locked=task.locked_session.is_locked if task.locked_session else False,
                            is_provisional=req.is_provisional,
                            sync_group_id=task.locked_session.sync_group_id if task.locked_session else None,
                            split_group_id=task.locked_session.split_group_id if task.locked_session else None,
                            split_part_index=task.locked_session.split_part_index if task.locked_session else None,
                        )
                    )
                    scheduled_count_by_req_group[(req.requirement_id, task.group_id)] += task.duration
                    break

    sessions.sort(key=lambda s: (s.division_name, s.day_of_week, s.start_period, s.practical_group_name or ""))

    unscheduled: list[SolverUnscheduledItem] = []
    total_required_hours = 0
    total_scheduled_hours = 0

    for req in solver_input.requirements:
        if req.is_excluded or req.division_id is None:
            continue
        target_groups: list[int | None] = list(req.group_ids) if req.group_ids else [None]
        req_total = req.weekly_hours * len(target_groups)
        sched_total = sum(scheduled_count_by_req_group[(req.requirement_id, gid)] for gid in target_groups)
        total_required_hours += req_total
        total_scheduled_hours += sched_total
        rem = req_total - sched_total
        if rem > 0:
            labels = (
                ",".join(groups_by_id[g].name for g in req.group_ids if g in groups_by_id)
                if req.group_ids
                else "ALL"
            )
            reason = (
                f"{req.division_name} regular P1-P6 capacity is 30h/week while total requirement exceeds 30 slots; "
                f"compulsory core and practical sessions were prioritized first."
            )
            unscheduled.append(
                SolverUnscheduledItem(
                    requirement_id=req.requirement_id,
                    division_name=req.division_name,
                    subject_name=req.subject_name,
                    faculty_display=req.display_faculty_code,
                    session_type=req.session_type,
                    target_group_labels=labels,
                    required_hours=req_total,
                    scheduled_hours=sched_total,
                    remaining_hours=rem,
                    status="UNSCHEDULED" if sched_total == 0 else "PARTIALLY SCHEDULED",
                    reason=reason,
                )
            )

    total_unscheduled_hours = max(0, total_required_hours - total_scheduled_hours)
    occupancy = compute_occupancy_metrics(solver_input, sessions)
    weekly_summary = compute_division_weekly_summary(solver_input, sessions, unscheduled)
    cross_check = validate_schedule(solver_input, sessions, unscheduled)
    diff = _compute_diff(solver_input.baseline_sessions, sessions)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        out_status = "INFEASIBLE"
    elif total_unscheduled_hours > 0:
        out_status = "PARTIAL"
    elif status_code == cp_model.OPTIMAL:
        out_status = "OPTIMAL"
    else:
        out_status = "FEASIBLE"

    return SolverOutput(
        status=out_status,
        objective_score=float(solver.ObjectiveValue()) if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE) else 0.0,
        solve_time_ms=elapsed_ms,
        total_required_hours=total_required_hours,
        total_scheduled_hours=total_scheduled_hours,
        total_unscheduled_hours=total_unscheduled_hours,
        sessions=sessions,
        unscheduled=unscheduled,
        occupancy=occupancy,
        weekly_summary=weekly_summary,
        cross_check=cross_check,
        diff_from_baseline=diff,
    )


def _add_non_overlap_constraint(
    model: cp_model.CpModel,
    tagged_vars: list[tuple[cp_model.IntVar, bool]],
) -> None:
    """Enforce non-overlap while tolerating pre-existing clashes among already-fixed sessions."""
    if not tagged_vars:
        return
    fixed_count = sum(1 for _, is_fx in tagged_vars if is_fx)
    non_fixed = [v for v, is_fx in tagged_vars if not is_fx]
    if fixed_count >= 2:
        if non_fixed:
            model.Add(sum(non_fixed) == 0)
    elif len(tagged_vars) > 1:
        model.Add(sum(v for v, _ in tagged_vars) <= 1)


def _add_whole_vs_group_constraint(
    model: cp_model.CpModel,
    whole_tagged: list[tuple[cp_model.IntVar, bool]],
    group_tagged: list[tuple[cp_model.IntVar, bool]],
    group_count: int,
) -> None:
    """Prevent whole-class lectures overlapping batch sessions while tolerating fixed pre-existing overlaps."""
    if not whole_tagged or not group_tagged:
        return
    fixed_w = sum(1 for _, fx in whole_tagged if fx)
    fixed_g = sum(1 for _, fx in group_tagged if fx)
    non_fixed_w = [v for v, fx in whole_tagged if not fx]
    non_fixed_g = [v for v, fx in group_tagged if not fx]
    cap = max(1, group_count)
    if fixed_w >= 1 and fixed_g >= 1:
        if non_fixed_w:
            model.Add(sum(non_fixed_w) == 0)
        if non_fixed_g:
            model.Add(sum(non_fixed_g) == 0)
    elif fixed_w >= 1:
        if non_fixed_g:
            model.Add(sum(non_fixed_g) == 0)
    elif fixed_g >= 1:
        if non_fixed_w:
            model.Add(sum(non_fixed_w) == 0)
    else:
        w_vars = [v for v, _ in whole_tagged]
        g_vars = [v for v, _ in group_tagged]
        model.Add(sum(w_vars) * cap + sum(g_vars) <= cap)


def _solve_cascade_stage(
    solver_input: SolverInput,
    baseline_sessions: list[SolverSessionSnapshot],
    moving_session_ids: set[int],
    extra_fixed_ids: set[int],
    target_day: int | None = None,
    target_start_period: int | None = None,
    *,
    target_room_id: int | None = None,
    target_faculty_id: int | None = None,
    clear_faculty: bool = False,
    target_display_faculty_code: str | None = None,
    move_coordinated: bool = True,
    same_slot_only: bool = False,
    flexible_slot_for_moving: bool = False,
    max_time_seconds: float = 5.0,
) -> tuple[bool, list[SolverSessionSnapshot], list[SessionDiffItem], str]:
    model = cp_model.CpModel()
    cfg = solver_input.config
    rooms_by_id = {r.id: r for r in solver_input.rooms}
    classrooms = [r for r in solver_input.rooms if r.room_type == "CLASSROOM"]
    labs = [r for r in solver_input.rooms if r.room_type == "LAB"]
    other_rooms = [r for r in solver_input.rooms if r.room_type not in ("CLASSROOM", "LAB")]
    divs_by_id = {d.id: d for d in solver_input.divisions}
    groups_by_id = {g.id: g for g in solver_input.groups}
    req_att_by_id = {r.requirement_id: r.attendance_count for r in solver_input.requirements}

    pref_ranks: dict[tuple[int, int], int] = {}
    for pref in solver_input.room_preferences:
        pref_ranks[(pref.subject_id, pref.room_id)] = pref.priority_rank

    blocked_slots: set[tuple[int, int, int]] = set()
    blocked_room_slots: set[tuple[int, int, int]] = set(solver_input.blocked_room_slots)
    unavailable_days: set[tuple[int, int]] = set()
    external_hours_by_fac: dict[int, int] = defaultdict(int)
    for fac in solver_input.faculty:
        for comm in fac.commitments:
            if comm.commitment_type == "BLOCKED_SLOT" and comm.day_of_week is not None and comm.period_no is not None:
                blocked_slots.add((fac.id, comm.day_of_week, comm.period_no))
            elif comm.commitment_type == "UNAVAILABLE_DAY" and comm.day_of_week is not None:
                unavailable_days.add((fac.id, comm.day_of_week))
            elif comm.commitment_type == "EXTERNAL_HOURS":
                external_hours_by_fac[fac.id] += comm.weekly_hours

    def _compatible_rooms(s: SolverSessionSnapshot, pool: list) -> list:
        need_cap = (
            (groups_by_id[s.practical_group_id].student_count if s.practical_group_id in groups_by_id else None)
            or req_att_by_id.get(s.requirement_id or -1)
            or (divs_by_id[s.division_id].student_count if s.division_id in divs_by_id else None)
        )
        return [r for r in pool if r.capacity is None or need_cap is None or r.capacity >= need_cap]

    def _candidate_rooms_for_session(s: SolverSessionSnapshot, is_moving_s: bool) -> list:
        if (
            is_moving_s
            and target_room_id is not None
            and not same_slot_only
            and not flexible_slot_for_moving
            and (not move_coordinated or len(moving_session_ids) == 1)
        ):
            return [rooms_by_id[target_room_id]] if target_room_id in rooms_by_id else []
        if s.session_type == "PRACTICAL":
            cand = _compatible_rooms(s, labs)
            if not cfg.enforce_lab_only_practical:
                for cr in _compatible_rooms(s, classrooms + other_rooms):
                    if all(x.id != cr.id for x in cand):
                        cand.append(cr)
            if s.room_id in rooms_by_id and all(x.id != s.room_id for x in cand):
                cand.append(rooms_by_id[s.room_id])
            return cand
        cand = _compatible_rooms(s, classrooms + other_rooms)
        if not cfg.enforce_classroom_only_theory and s.room_id in rooms_by_id and all(x.id != s.room_id for x in cand):
            cand.append(rooms_by_id[s.room_id])
        elif s.room_id in rooms_by_id and rooms_by_id[s.room_id].room_type == "CLASSROOM" and all(x.id != s.room_id for x in cand):
            cand.append(rooms_by_id[s.room_id])
        return cand

    # Group coordinated non-split practical siblings so unlocked batches stay synchronized when cascaded
    cluster_members: dict[tuple, list[int]] = defaultdict(list)
    for idx, s in enumerate(baseline_sessions):
        if s.session_type == "PRACTICAL" and s.duration_periods == 2 and not s.split_group_id:
            div_has_op = any(
                g.division_id == s.division_id and g.group_type == "OPERATIONAL_GROUP"
                for g in solver_input.groups
            )
            if not div_has_op:
                ck = ("SYNC", s.sync_group_id) if s.sync_group_id else ("WIN", s.division_id, s.day_of_week, s.start_period)
                cluster_members[ck].append(idx)

    # Ensure extra_fixed_ids never splits a coordinated cluster partway
    expanded_fixed = set(extra_fixed_ids)
    for mems in cluster_members.values():
        if any(baseline_sessions[m].session_id in expanded_fixed for m in mems):
            for m in mems:
                if baseline_sessions[m].session_id is not None and baseline_sessions[m].session_id not in moving_session_ids:
                    expanded_fixed.add(baseline_sessions[m].session_id)

    sess_vars: dict[int, dict[tuple[int, int, int], cp_model.IntVar]] = defaultdict(dict)
    faculty_covers: dict[tuple[int, int, int], list[tuple[cp_model.IntVar, bool]]] = defaultdict(list)
    room_covers: dict[tuple[int, int, int], list[tuple[cp_model.IntVar, bool]]] = defaultdict(list)
    div_whole_covers: dict[tuple[int, int, int], list[tuple[cp_model.IntVar, bool]]] = defaultdict(list)
    div_group_covers: dict[tuple[int, int, int, int], list[tuple[cp_model.IntVar, bool]]] = defaultdict(list)
    div_non_split_prac: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    fixed_non_split_prac_keys: dict[tuple[int, int], set[tuple]] = defaultdict(set)
    split_day_vars: dict[tuple[int, str, int], list[cp_model.IntVar]] = defaultdict(list)
    split_morn_vars: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    # Compute division capacity pressure so divisions fitting inside <=30 P1-P6 slots never lose
    # capacity to overflowing (>30h) divisions' optional/marginal sessions
    div_completable: dict[int, bool] = {}
    for dv in solver_input.divisions:
        w_hrs = sum(
            r.weekly_hours
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and not r.group_ids
        )
        g_totals = [
            sum(
                r.weekly_hours
                for r in solver_input.requirements
                if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and gid in r.group_ids
            )
            for gid in dv.group_ids
        ]
        ungrouped_pr = sum(
            r.weekly_hours
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and r.session_type == "PRACTICAL" and not r.group_ids
        )
        eff_pr = max(g_totals, default=0) + ungrouped_pr
        # If BE-style >3 subjects across 3 batches, batch-slots = ceil(sum / n_batches) aligned to 2h blocks
        tot_batch_pr = sum(g_totals)
        if dv.group_ids and tot_batch_pr > len(dv.group_ids) * eff_pr:
            eff_pr = (tot_batch_pr + len(dv.group_ids) - 1) // len(dv.group_ids)
        # Note: for BE (14 TH + 8 PR = 22), TE-A/B (30 <= 30), SE-A (33 > 30), SE-B (34 > 30)
        tot_subj_pr = sum(
            r.weekly_hours * max(1, len(r.group_ids))
            for r in solver_input.requirements
            if not r.is_excluded and not getattr(r, "is_supplementary", False) and r.division_id == dv.id and r.session_type == "PRACTICAL"
        )
        approx_windows_hrs = max(eff_pr, (tot_subj_pr + max(1, len(dv.group_ids)) - 1) // max(1, len(dv.group_ids)))
        if not dv.group_ids:
            approx_windows_hrs = tot_subj_pr
        div_completable[dv.id] = (w_hrs + approx_windows_hrs) <= 30

    objective_terms: list[cp_model.LinearExpr] = []

    for idx, s in enumerate(baseline_sessions):
        is_moving = s.session_id in moving_session_ids
        is_fixed = s.is_locked or (s.session_id in expanded_fixed and not is_moving)
        apply_fac_change = is_moving and (not move_coordinated or len(moving_session_ids) == 1)
        if apply_fac_change and clear_faculty:
            eff_fac = None
            eff_sec = None
        elif apply_fac_change and target_faculty_id is not None:
            eff_fac = target_faculty_id
            eff_sec = None
        else:
            eff_fac = s.faculty_id
            eff_sec = s.secondary_faculty_id

        home_id = divs_by_id[s.division_id].home_classroom_id if s.division_id in divs_by_id else None

        if is_fixed:
            cand_days = [s.day_of_week]
            cand_starts = [s.start_period]
            cand_rooms = [rooms_by_id[s.room_id]] if s.room_id in rooms_by_id else []
        elif is_moving and same_slot_only:
            cand_days = [s.day_of_week]
            cand_starts = [s.start_period]
            cand_rooms = _candidate_rooms_for_session(s, True)
        elif is_moving and not flexible_slot_for_moving:
            if target_day is None or target_start_period is None:
                return False, [], [], "Target day and period are required for move cascade."
            cand_days = [target_day]
            cand_starts = [target_start_period]
            cand_rooms = _candidate_rooms_for_session(s, True)
        else:
            cand_days = list(range(5))
            if s.duration_periods == 2:
                cand_starts = [1, 3, 5]
            elif s.start_period == 7 or not cfg.enforce_p7_outside_syllabus:
                cand_starts = [1, 2, 3, 4, 5, 6, 7]
            else:
                cand_starts = [1, 2, 3, 4, 5, 6]
            cand_rooms = _candidate_rooms_for_session(s, is_moving)

        vars_for_s: list[cp_model.IntVar] = []
        for d in cand_days:
            if not is_fixed:
                if eff_fac is not None and (eff_fac, d) in unavailable_days:
                    continue
                if eff_sec is not None and (eff_sec, d) in unavailable_days:
                    continue
            for p in cand_starts:
                allow_p7_here = (
                    is_fixed
                    or (is_moving and not flexible_slot_for_moving and not same_slot_only and p == 7)
                    or s.start_period == 7
                    or not cfg.enforce_p7_outside_syllabus
                )
                max_p_end = 7 if (p == 7 and s.duration_periods == 1 and allow_p7_here) else 6
                if not is_fixed:
                    if p + s.duration_periods - 1 > max_p_end:
                        continue
                    if s.duration_periods == 2 and p not in (1, 3, 5):
                        continue
                periods = [p + off for off in range(s.duration_periods)]
                if not is_fixed:
                    if eff_fac is not None and any((eff_fac, d, pp) in blocked_slots for pp in periods):
                        continue
                    if eff_sec is not None and any((eff_sec, d, pp) in blocked_slots for pp in periods):
                        continue

                for r in cand_rooms:
                    v = model.NewBoolVar(f"cm_{idx}_{d}_{p}_{r.id}")
                    sess_vars[idx][(d, p, r.id)] = v
                    vars_for_s.append(v)

                    if not is_fixed and d == s.day_of_week and p == s.start_period and r.id == s.room_id:
                        model.AddHint(v, 1)

                    for pp in periods:
                        if eff_fac is not None:
                            faculty_covers[(eff_fac, d, pp)].append((v, is_fixed))
                        if eff_sec is not None:
                            faculty_covers[(eff_sec, d, pp)].append((v, is_fixed))
                        room_covers[(r.id, d, pp)].append((v, is_fixed))
                        if s.practical_group_id is None and s.session_type != "PRACTICAL":
                            div_whole_covers[(s.division_id, d, pp)].append((v, is_fixed))
                        else:
                            if s.practical_group_id is not None:
                                div_group_covers[(s.division_id, s.practical_group_id, d, pp)].append((v, is_fixed))
                            if not s.split_group_id:
                                blk_start = 1 if pp <= 2 else (3 if pp <= 4 else 5)
                                div_non_split_prac[(s.division_id, d, blk_start)].append(v)
                                if is_fixed:
                                    fixed_non_split_prac_keys[(s.division_id, d)].add(("BLK", blk_start))

                    if s.split_group_id:
                        split_day_vars[(s.division_id, s.split_group_id, d)].append(v)
                        if any(pp in (1, 2) for pp in periods):
                            split_morn_vars[(s.division_id, d)].append(v)

                    if not is_moving and not is_fixed:
                        if d == s.day_of_week and p == s.start_period and r.id == s.room_id:
                            objective_terms.append(150_000 * v)
                        elif d == s.day_of_week and p == s.start_period:
                            objective_terms.append(80_000 * v)
                        elif d == s.day_of_week:
                            objective_terms.append(2_500 * v)
                        if r.id != s.room_id and (s.subject_id or -1, r.id) in pref_ranks:
                            objective_terms.append(max(20, 150 - 20 * pref_ranks[(s.subject_id or -1, r.id)]) * v)
                    elif is_moving and not is_fixed:
                        if same_slot_only or flexible_slot_for_moving:
                            if d == s.day_of_week and p == s.start_period and r.id == s.room_id:
                                objective_terms.append(150_000 * v)
                            elif d == s.day_of_week and p == s.start_period:
                                objective_terms.append(80_000 * v)
                            elif d == s.day_of_week:
                                objective_terms.append(2_500 * v)
                        if r.id == s.room_id:
                            objective_terms.append(50_000 * v)

                    if not is_fixed:
                        if home_id is not None and r.id == home_id and s.session_type != "PRACTICAL":
                            objective_terms.append(5_000 * v)
                        if s.session_type == "PRACTICAL":
                            if r.room_type == "LAB":
                                objective_terms.append(10_000 * v)
                            rank = pref_ranks.get((s.subject_id or -1, r.id))
                            if rank is not None:
                                objective_terms.append(max(20, 300 - 25 * rank) * v)

        if not vars_for_s:
            return False, [], [], f"No feasible slot/room candidates remain for {s.division_name} {s.subject_short_name}."
        model.Add(sum(vars_for_s) == 1)

    if not same_slot_only:
        for mems in cluster_members.values():
            if len(mems) <= 1:
                continue
            unlocked_mems = [
                m for m in mems
                if not baseline_sessions[m].is_locked
                and baseline_sessions[m].session_id not in expanded_fixed
                and (move_coordinated or baseline_sessions[m].session_id not in moving_session_ids)
            ]
            if len(unlocked_mems) <= 1:
                continue
            anchor = unlocked_mems[0]
            for d in range(5):
                for p_start in (1, 3, 5):
                    anchor_dp = [v for (dd, pp, _), v in sess_vars[anchor].items() if dd == d and pp == p_start]
                    for other in unlocked_mems[1:]:
                        other_dp = [v for (dd, pp, _), v in sess_vars[other].items() if dd == d and pp == p_start]
                        if anchor_dp and other_dp:
                            model.Add(sum(anchor_dp) == sum(other_dp))

    # Hard Non-Overlap: Faculty & Rooms & External Hours Cap
    for tagged in faculty_covers.values():
        _add_non_overlap_constraint(model, tagged)

    for fac in solver_input.faculty:
        ext = external_hours_by_fac.get(fac.id, 0)
        if ext > 0:
            all_f = []
            for d in range(5):
                for p in range(1, 8):
                    vl = [v for v, _ in faculty_covers.get((fac.id, d, p), [])]
                    if vl:
                        b = model.NewBoolVar(f"cf_{fac.id}_{d}_{p}")
                        model.AddMaxEquality(b, vl)
                        all_f.append(b)
            if all_f:
                model.Add(sum(all_f) <= max(0, 30 - ext))

    for tagged in room_covers.values():
        _add_non_overlap_constraint(model, tagged)

    # Hard Per-Division Class vs Batch + Conditional Rules 1, 2, 3
    whole_hours_by_div: dict[int, int] = defaultdict(int)
    for req in solver_input.requirements:
        if not req.is_excluded and req.division_id is not None and not req.group_ids:
            whole_hours_by_div[req.division_id] += req.weekly_hours

    split_groups_by_div: dict[int, set[str]] = defaultdict(set)
    for div_id_k, sgid_k, _ in split_day_vars:
        split_groups_by_div[div_id_k].add(sgid_k)

    for div in solver_input.divisions:
        div_gids = [g.id for g in solver_input.groups if g.division_id == div.id]
        has_op_groups = any(g.division_id == div.id and g.group_type == "OPERATIONAL_GROUP" for g in solver_input.groups)

        div_lec_mornings: list[cp_model.IntVar] = []
        div_morn_pracs: list[cp_model.IntVar] = []

        for d in range(5):
            day_prac_units: list[cp_model.IntVar] = []
            morn_prac_pieces: list[cp_model.IntVar] = list(split_morn_vars.get((div.id, d), []))

            # Check P1..P6 (plus P7 for 1-hr lectures)
            for p_start in (1, 3, 5):
                w0 = div_whole_covers.get((div.id, d, p_start), [])
                w1 = div_whole_covers.get((div.id, d, p_start + 1), [])
                _add_non_overlap_constraint(model, w0)
                _add_non_overlap_constraint(model, w1)

                g_period_0: list[tuple[cp_model.IntVar, bool]] = []
                g_period_1: list[tuple[cp_model.IntVar, bool]] = []
                for gid in div_gids:
                    g0 = div_group_covers.get((div.id, gid, d, p_start), [])
                    g1 = div_group_covers.get((div.id, gid, d, p_start + 1), [])
                    _add_non_overlap_constraint(model, g0)
                    _add_non_overlap_constraint(model, g1)
                    g_period_0.extend(g0)
                    g_period_1.extend(g1)

                _add_whole_vs_group_constraint(model, w0, g_period_0, len(div_gids))
                _add_whole_vs_group_constraint(model, w1, g_period_1, len(div_gids))
                if has_op_groups:
                    _add_non_overlap_constraint(model, g_period_0)
                    _add_non_overlap_constraint(model, g_period_1)

                ns_vars = div_non_split_prac.get((div.id, d, p_start), [])
                if ns_vars:
                    pw = model.NewBoolVar(f"cpw_{div.id}_{d}_{p_start}")
                    model.AddMaxEquality(pw, ns_vars)
                    day_prac_units.append(pw)
                    if p_start == 1:
                        morn_prac_pieces.append(pw)

            # Also prevent clashes on P7
            w7 = div_whole_covers.get((div.id, d, 7), [])
            _add_non_overlap_constraint(model, w7)
            g7_all: list[tuple[cp_model.IntVar, bool]] = []
            for gid in div_gids:
                g7 = div_group_covers.get((div.id, gid, d, 7), [])
                _add_non_overlap_constraint(model, g7)
                g7_all.extend(g7)
            _add_whole_vs_group_constraint(model, w7, g7_all, len(div_gids))

            for sgid in split_groups_by_div.get(div.id, set()):
                svs = split_day_vars.get((div.id, sgid, d), [])
                if svs:
                    sp_u = model.NewBoolVar(f"csp_{div.id}_{sgid}_{d}")
                    model.AddMaxEquality(sp_u, svs)
                    day_prac_units.append(sp_u)

            fixed_prac_cnt = len(fixed_non_split_prac_keys.get((div.id, d), set()))
            if day_prac_units and cfg.enforce_max_2_practical_slots and fixed_prac_cnt <= cfg.max_practical_blocks_per_day_per_div:
                model.Add(sum(day_prac_units) <= cfg.max_practical_blocks_per_day_per_div)

            morn_pr_flag = model.NewBoolVar(f"cmpr_{div.id}_{d}")
            if morn_prac_pieces:
                model.AddMaxEquality(morn_pr_flag, morn_prac_pieces)
            else:
                model.Add(morn_pr_flag == 0)
            div_morn_pracs.append(morn_pr_flag)

            w_p1 = [v for v, _ in div_whole_covers.get((div.id, d, 1), [])]
            w_p2 = [v for v, _ in div_whole_covers.get((div.id, d, 2), [])]
            lec_m = model.NewBoolVar(f"clm_{div.id}_{d}")
            if w_p1 and w_p2:
                model.Add(lec_m <= sum(w_p1))
                model.Add(lec_m <= sum(w_p2))
                model.Add(lec_m + morn_pr_flag <= 1)
            else:
                model.Add(lec_m == 0)
            div_lec_mornings.append(lec_m)

        min_morn = cfg.min_lecture_only_mornings_per_div
        if cfg.enforce_min_3_lecture_mornings and whole_hours_by_div[div.id] >= 2 * min_morn:
            model.Add(sum(div_lec_mornings) >= min_morn)
            model.Add(sum(div_morn_pracs) <= max(0, 5 - min_morn))

    if objective_terms:
        model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = min(float(max_time_seconds), 20.0)
    solver.parameters.num_search_workers = cfg.num_workers
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return (
            False,
            [],
            [],
            "No feasible arrangement exists without violating locked blocks or hard constraints.",
        )

    out_snaps: list[SolverSessionSnapshot] = []
    diffs: list[SessionDiffItem] = []
    for idx, s in enumerate(baseline_sessions):
        is_moving = s.session_id in moving_session_ids
        chosen = None
        for (d, p, rid), v in sess_vars[idx].items():
            if solver.Value(v) == 1:
                chosen = (d, p, rid)
                break
        if chosen is None:
            return False, [], [], "Solver failed to place all active sessions."
        nd, np_start, nrid = chosen
        nroom = rooms_by_id[nrid]
        upd = s.model_copy()
        upd.day_of_week = nd
        upd.start_period = np_start
        upd.room_id = nroom.id
        upd.room_code = nroom.code
        apply_fac_change = is_moving and (not move_coordinated or len(moving_session_ids) == 1)
        if apply_fac_change and clear_faculty:
            upd.faculty_id = None
            upd.secondary_faculty_id = None
            upd.display_faculty_code = target_display_faculty_code or "NONE"
        elif apply_fac_change and target_faculty_id is not None:
            fac_obj = next((f for f in solver_input.faculty if f.id == target_faculty_id), None)
            if fac_obj:
                upd.faculty_id = fac_obj.id
                upd.secondary_faculty_id = None
                upd.display_faculty_code = fac_obj.code
        out_snaps.append(upd)

        if (
            (nd, np_start, nrid) != (s.day_of_week, s.start_period, s.room_id)
            or upd.faculty_id != s.faculty_id
            or upd.display_faculty_code != s.display_faculty_code
        ):
            diffs.append(
                SessionDiffItem(
                    change_type="MOVED",
                    session_id=s.session_id,
                    subject_name=s.subject_name,
                    division_name=s.division_name,
                    practical_group_name=s.practical_group_name,
                    faculty_display=upd.display_faculty_code,
                    from_slot=f"{DAY_LABELS[s.day_of_week]} P{s.start_period} ({s.room_code})",
                    to_slot=f"{DAY_LABELS[nd]} P{np_start} ({nroom.code})",
                )
            )

    return True, out_snaps, diffs, f"Resolved via cascading rearrangement ({len(diffs)} block(s) adjusted)."


def solve_cascading_move(
    solver_input: SolverInput,
    baseline_sessions: list[SolverSessionSnapshot],
    moving_session_ids: set[int],
    target_day: int,
    target_start_period: int,
    *,
    target_room_id: int | None = None,
    target_faculty_id: int | None = None,
    clear_faculty: bool = False,
    target_display_faculty_code: str | None = None,
    move_coordinated: bool = True,
    max_time_seconds: float = 10.0,
) -> tuple[bool, list[SolverSessionSnapshot], list[SessionDiffItem], str]:
    """3-Stage Progressive Cascading Rescheduler (Division-local -> Shared-day -> Department-wide).

    Stage 1 fixes unrelated divisions outside conflicting faculty/rooms/target day (~0.2s, minimal moves).
    Stage 2 widens to both target_day and source_day across classes.
    Stage 3 opens all unlocked sessions with warm baseline hints if deeper multi-day chains are required.
    """
    moving_objs = [s for s in baseline_sessions if s.session_id in moving_session_ids]
    target_divs = {s.division_id for s in moving_objs}
    src_days = {s.day_of_week for s in moving_objs}
    moving_facs = {f for s in moving_objs for f in (s.faculty_id, s.secondary_faculty_id) if f is not None}
    moving_rooms = {s.room_id for s in moving_objs}

    # Stage 1: only allow target division + sessions sharing faculty, rooms, or colliding on target_day
    stage1_fixed = {
        s.session_id
        for s in baseline_sessions
        if s.session_id is not None
        and s.session_id not in moving_session_ids
        and s.division_id not in target_divs
        and s.faculty_id not in moving_facs
        and s.secondary_faculty_id not in moving_facs
        and s.room_id not in moving_rooms
        and s.day_of_week != target_day
    }
    ok1, sn1, df1, msg1 = _solve_cascade_stage(
        solver_input,
        baseline_sessions,
        moving_session_ids,
        stage1_fixed,
        target_day,
        target_start_period,
        target_room_id=target_room_id,
        target_faculty_id=target_faculty_id,
        clear_faculty=clear_faculty,
        target_display_faculty_code=target_display_faculty_code,
        move_coordinated=move_coordinated,
        max_time_seconds=min(2.0, max_time_seconds),
    )
    if ok1:
        return ok1, sn1, df1, msg1

    # Stage 2: also free same-day sessions on source days and target day across divisions
    stage2_fixed = {
        s.session_id
        for s in baseline_sessions
        if s.session_id is not None
        and s.session_id not in moving_session_ids
        and s.division_id not in target_divs
        and s.faculty_id not in moving_facs
        and s.secondary_faculty_id not in moving_facs
        and s.day_of_week not in (src_days | {target_day})
    }
    ok2, sn2, df2, msg2 = _solve_cascade_stage(
        solver_input,
        baseline_sessions,
        moving_session_ids,
        stage2_fixed,
        target_day,
        target_start_period,
        target_room_id=target_room_id,
        target_faculty_id=target_faculty_id,
        clear_faculty=clear_faculty,
        target_display_faculty_code=target_display_faculty_code,
        move_coordinated=move_coordinated,
        max_time_seconds=min(3.0, max_time_seconds),
    )
    if ok2:
        return ok2, sn2, df2, msg2

    # Stage 3: Full unlocked department fallback with AddHint warm-start
    return _solve_cascade_stage(
        solver_input,
        baseline_sessions,
        moving_session_ids,
        set(),
        target_day,
        target_start_period,
        target_room_id=target_room_id,
        target_faculty_id=target_faculty_id,
        clear_faculty=clear_faculty,
        target_display_faculty_code=target_display_faculty_code,
        move_coordinated=move_coordinated,
        max_time_seconds=max_time_seconds,
    )


def solve_conflict_resolution(
    solver_input: SolverInput,
    baseline_sessions: list[SolverSessionSnapshot],
    conflict_session_ids: set[int],
    *,
    max_time_seconds: float = 8.0,
) -> tuple[bool, list[SolverSessionSnapshot], list[SessionDiffItem], str]:
    """Repair an existing hard conflict using flexible classroom reassignment before slot shifting.

    Progression:
      R0: Same-slot compatible classroom reassignment only (keeps all times unchanged).
      R1: Move/reassign unlocked sessions within the conflict set while keeping unrelated sessions fixed.
      R2: Same-division / same-day localized cascading rearrangement.
      R3: Department-wide unlocked rearrangement with strong preservation hints.
    """
    unlocked_conflict = {
        s.session_id
        for s in baseline_sessions
        if s.session_id is not None and s.session_id in conflict_session_ids and not s.is_locked
    }
    if not unlocked_conflict:
        return (
            False,
            [],
            [],
            "All sessions involved in this conflict are locked. Unlock at least one session first.",
        )

    all_other_ids = {
        s.session_id
        for s in baseline_sessions
        if s.session_id is not None and s.session_id not in unlocked_conflict
    }
    conflict_objs = [s for s in baseline_sessions if s.session_id in unlocked_conflict]
    c_divs = {s.division_id for s in conflict_objs}
    c_days = {s.day_of_week for s in conflict_objs}
    c_facs = {f for s in conflict_objs for f in (s.faculty_id, s.secondary_faculty_id) if f is not None}
    c_rooms = {s.room_id for s in conflict_objs}

    stage2_fixed = {
        s.session_id
        for s in baseline_sessions
        if s.session_id is not None
        and s.session_id not in unlocked_conflict
        and s.division_id not in c_divs
        and s.faculty_id not in c_facs
        and s.secondary_faculty_id not in c_facs
        and s.room_id not in c_rooms
        and s.day_of_week not in c_days
    }

    attempts: list[tuple[str, set[int], bool, bool, float]] = [
        ("Same-slot compatible classroom reassignment", all_other_ids, True, False, 1.5),
        ("Direct slot/room adjustment of conflicting block", all_other_ids, False, True, 2.0),
        ("Localized division/day rearrangement", stage2_fixed, False, True, 3.0),
        ("Department-wide unlocked rearrangement", set(), False, True, max_time_seconds),
    ]

    for label, fixed_set, same_slot, flex_slot, limit_s in attempts:
        ok, snaps, diffs, _ = _solve_cascade_stage(
            solver_input,
            baseline_sessions,
            unlocked_conflict,
            fixed_set,
            None,
            None,
            same_slot_only=same_slot,
            flexible_slot_for_moving=flex_slot,
            move_coordinated=False,
            max_time_seconds=limit_s,
        )
        if ok and diffs:
            impact = evaluate_move_impact(solver_input, baseline_sessions, snaps)
            if impact.allowed and impact.resolved_conflicts:
                return (
                    True,
                    snaps,
                    diffs,
                    f"{label} resolved {len(impact.resolved_conflicts)} conflict(s) ({len(diffs)} block(s) adjusted).",
                )

    return (
        False,
        [],
        [],
        "No conflict-free automatic rearrangement found under current locked blocks.",
    )


def find_nearest_feasible_alternatives(
    solver_input: SolverInput,
    baseline_sessions: list[SolverSessionSnapshot],
    moving_session_ids: set[int],
    preferred_day: int,
    preferred_period: int,
    *,
    move_coordinated: bool = True,
    max_alternatives: int = 3,
) -> list[CascadeAlternative]:
    """Probe nearby candidate slots to suggest closest feasible arrangements when a move is impossible."""
    sample = next((s for s in baseline_sessions if s.session_id in moving_session_ids), None)
    if not sample or sample.is_locked:
        return []

    starts = [1, 3, 5] if sample.duration_periods == 2 else [1, 2, 3, 4, 5, 6]
    ordered_candidates = sorted(
        [(d, p) for d in range(5) for p in starts if not (d == preferred_day and p == preferred_period) and not (d == sample.day_of_week and p == sample.start_period)],
        key=lambda dp: (0 if dp[0] == preferred_day else abs(dp[0] - preferred_day), abs(dp[1] - preferred_period)),
    )

    alts: list[CascadeAlternative] = []
    for d, p in ordered_candidates[:10]:
        ok, _, diffs, summary = solve_cascading_move(
            solver_input,
            baseline_sessions,
            moving_session_ids,
            d,
            p,
            move_coordinated=move_coordinated,
            max_time_seconds=1.2,
        )
        if ok:
            mode = "DIRECT" if len(diffs) <= len(moving_session_ids) else "CASCADE"
            alts.append(
                CascadeAlternative(
                    day_of_week=d,
                    day_name=DAY_LABELS[d],
                    start_period=p,
                    mode=mode,
                    moved_count=len(diffs),
                    summary=summary,
                )
            )
            if len(alts) >= max_alternatives:
                break
    return alts
