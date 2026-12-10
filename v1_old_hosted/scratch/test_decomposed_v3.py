import sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path("backend").resolve()))

from ortools.sat.python import cp_model
from app.core.database import SessionLocal
from app.engine.contracts import SolverConfig, SolverFacultyCommitment, SolverInput, SolverTaskRequirement
from app.engine.solver import solve_timetable
from app.engine.validator import compute_unscheduled_items, validate_schedule
from app.services.scheduler_bridge import build_solver_input_from_db

db = SessionLocal()
try:
    v2_in = build_solver_input_from_db(db, 1, base_version_id=43, locked_only=False)
    v3_in = build_solver_input_from_db(db, 1, base_version_id=44, locked_only=False)
    v4_in = build_solver_input_from_db(db, 1, base_version_id=45, locked_only=False)

    be_snaps = [s.model_copy() for s in v2_in.baseline_sessions if s.division_name == "BE"]
    se_snaps = [s.model_copy() for s in v3_in.baseline_sessions if s.division_name in ("SE-A", "SE-B")]
    te_snaps = [s.model_copy() for s in v4_in.baseline_sessions if s.division_name in ("TE-A", "TE-B")]

    rooms_by_id = {r.id: r for r in v2_in.rooms}
    labs = [r for r in v2_in.rooms if r.room_type == "LAB"]
    be_busy_room = {(b.room_id, b.day_of_week, b.start_period + o) for b in be_snaps for o in range(b.duration_periods)}
    for b in be_snaps:
        rm = rooms_by_id.get(b.room_id)
        if b.session_type == "PRACTICAL" and rm and rm.room_type != "LAB":
            for lb in labs:
                if not any((lb.id, b.day_of_week, b.start_period + o) in be_busy_room for o in range(b.duration_periods)):
                    b.room_id = lb.id
                    b.room_code = lb.code
                    break
        if b.subject_short_name == "PROJ-II" or "Project Phase-II" in (b.subject_name or ""):
            r = next((x for x in v2_in.requirements if x.division_name == "BE" and (x.subject_id == b.subject_id or x.subject_short_name == "PROJ-II")), None)
            if r:
                b.requirement_id = r.requirement_id
                b.subject_id = r.subject_id
        if b.subject_short_name == "Project Phase" or b.session_type == "PROJECT":
            b.notes = "[SUPPLEMENTARY]"
        if b.start_period == 7:
            b.allow_p7_slot = True
            b.notes = "[P7_AUTHORIZED]"

    indep_sids = {r.subject_id for r in v2_in.requirements if r.batch_scheduling_mode == "INDEPENDENT"}
    for s in se_snaps:
        if s.subject_id in indep_sids:
            s.sync_group_id = None

    # Group SE sessions into atomic SE-A / SE-B day-slot windows from V3 (preserving exact lecture pairs & practical batch sets!)
    # Wait: simplify even more cleanly -> solve SE via CP-SAT with synthetic exact requirements AND hard constraint:
    # For every afternoon (d, p in {3,5}): sum(BE labs + SE labs at (d,p)) <= 4 !
    be_fac_comms = defaultdict(list)
    be_rooms = set()
    be_lab_count = defaultdict(int)
    for b in be_snaps:
        for o in range(b.duration_periods):
            p = b.start_period + o
            if p > 6:
                continue
            be_rooms.add((b.room_id, b.day_of_week, p))
            if b.session_type == "PRACTICAL" and o == 0:
                be_lab_count[(b.day_of_week, b.start_period)] += 1
            for fid in (b.faculty_id, b.secondary_faculty_id):
                if fid:
                    be_fac_comms[fid].append(
                        SolverFacultyCommitment(faculty_id=fid, commitment_type="BLOCKED_SLOT", day_of_week=b.day_of_week, period_no=p, title="BE Verbatim")
                    )

    # Check V3 SE slots: solve ONLY SE (34+34=68 sessions) keeping each session atomic, max V3 preservation,
    # enforcing (SE + BE) afternoon lab count <= 4 (and morning <= 4) so ALL 10 afternoon slots remain wide open for TE-A + TE-B!
    m = cp_model.CpModel()
    div_ids = sorted({s.division_id for s in se_snaps})
    x_vars = {}  # (idx, d, p, r_id)
    slot_fac = defaultdict(list)
    slot_room = defaultdict(list)
    div_slot_whole = defaultdict(list)
    div_slot_grp = defaultdict(list)
    div_slot_any_grp = defaultdict(list)
    slot_lab_units = defaultdict(list)  # (d, sp in {1,3,5}) -> list of vars using a lab

    for idx, s in enumerate(se_snaps):
        is_pr = s.session_type == "PRACTICAL"
        cand_ps = [1, 3, 5] if is_pr else [1, 2, 3, 4, 5, 6]
        if is_pr:
            cand_rooms = labs
        else:
            home_id = next(d.home_classroom_id for d in v2_in.divisions if d.id == s.division_id)
            cand_rooms = [rooms_by_id[home_id]]
        vlist = []
        for d in range(5):
            for p in cand_ps:
                ps = [p + o for o in range(s.duration_periods)]
                # Faculty clash against BE?
                f_bad = False
                for fid in (s.faculty_id, s.secondary_faculty_id):
                    if fid:
                        for c in be_fac_comms.get(fid, []):
                            if c.day_of_week == d and c.period_no in ps:
                                f_bad = True
                                break
                if f_bad:
                    continue
                for rm in cand_rooms:
                    if any((rm.id, d, pp) in be_rooms for pp in ps):
                        continue
                    v = m.NewBoolVar(f"se_{idx}_{d}_{p}_{rm.id}")
                    x_vars[(idx, d, p, rm.id)] = v
                    vlist.append(v)
                    for pp in ps:
                        if s.faculty_id:
                            slot_fac[(s.faculty_id, d, pp)].append(v)
                        if s.secondary_faculty_id:
                            slot_fac[(s.secondary_faculty_id, d, pp)].append(v)
                        slot_room[(rm.id, d, pp)].append(v)
                        if s.practical_group_id is None:
                            div_slot_whole[(s.division_id, d, pp)].append(v)
                        else:
                            div_slot_grp[(s.division_id, s.practical_group_id, d, pp)].append(v)
                            div_slot_any_grp[(s.division_id, d, pp)].append(v)
                    if is_pr:
                        slot_lab_units[(d, p)].append(v)
        m.Add(sum(vlist) == 1)

    for vlist in slot_fac.values():
        if len(vlist) > 1:
            m.Add(sum(vlist) <= 1)
    for vlist in slot_room.values():
        if len(vlist) > 1:
            m.Add(sum(vlist) <= 1)
    for vlist in div_slot_whole.values():
        if len(vlist) > 1:
            m.Add(sum(vlist) <= 1)
    for vlist in div_slot_grp.values():
        if len(vlist) > 1:
            m.Add(sum(vlist) <= 1)
    for (div_id, d, p), wlist in div_slot_whole.items():
        glist = div_slot_any_grp.get((div_id, d, p), [])
        if glist:
            hb = m.NewBoolVar(f"hpr_{div_id}_{d}_{p}")
            m.AddMaxEquality(hb, glist)
            m.Add(sum(wlist) + hb <= 1)

    # Afternoon capacity reserve for TE + BE: BE_labs + SE_labs <= 4 in every afternoon slot (so >=3 labs free for TE in ALL 10 afternoon slots!)
    # AND in morning P1-2: BE(0) + SE_labs <= 4
    for d in range(5):
        for sp in (1, 3, 5):
            lvars = slot_lab_units.get((d, sp), [])
            if lvars:
                limit = 4 - be_lab_count.get((d, sp), 0)
                m.Add(sum(lvars) <= max(0, limit))

    # Rules 1, 2, 3 on SE-A & SE-B
    for div_id in div_ids:
        morn_pracs = []
        lec_morns = []
        for d in range(5):
            win_flags = {}
            for sp in (1, 3, 5):
                gvars = div_slot_any_grp.get((div_id, d, sp), [])
                if gvars:
                    wf = m.NewBoolVar(f"wf_{div_id}_{d}_{sp}")
                    m.AddMaxEquality(wf, gvars)
                    win_flags[sp] = wf
            if win_flags:
                m.Add(sum(win_flags.values()) <= 2)
            # Lecture morning check: both P1 and P2 have whole-class lectures and P1 has no practical
            w1 = div_slot_whole.get((div_id, d, 1), [])
            w2 = div_slot_whole.get((div_id, d, 2), [])
            g1 = div_slot_any_grp.get((div_id, d, 1), [])
            lm = m.NewBoolVar(f"lm_{div_id}_{d}")
            if w1 and w2:
                b1 = m.NewBoolVar(f"b1_{div_id}_{d}")
                b2 = m.NewBoolVar(f"b2_{div_id}_{d}")
                m.Add(b1 == sum(w1))
                m.Add(b2 == sum(w2))
                m.AddMinEquality(lm, [b1, b2])
                if g1:
                    m.Add(sum(g1) == 0).OnlyEnforceIf(lm)
            else:
                m.Add(lm == 0)
            lec_morns.append(lm)
            if 1 in win_flags:
                morn_pracs.append(win_flags[1])
        m.Add(sum(lec_morns) >= 3)
        if morn_pracs:
            m.Add(sum(morn_pracs) <= 2)

    # Objective: maximize keeping exact (d, p, room) and (d, p) from V3
    obj = []
    for (idx, d, p, rid), v in x_vars.items():
        s = se_snaps[idx]
        if d == s.day_of_week and p == s.start_period and rid == s.room_id:
            obj.append(5000 * v)
        elif d == s.day_of_week and p == s.start_period:
            obj.append(4000 * v)
        elif d == s.day_of_week:
            obj.append(300 * v)
    m.Maximize(sum(obj))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = 15
    st = sol.Solve(m)
    print("SE solve status:", sol.StatusName(st), "time:", round(sol.WallTime()*1000), "ms")
    assert st in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    adj_se = []
    exact_cnt = 0
    for idx, s in enumerate(se_snaps):
        for (ii, d, p, rid), v in x_vars.items():
            if ii == idx and sol.Value(v) == 1:
                if d == s.day_of_week and p == s.start_period:
                    exact_cnt += 1
                adj_se.append(s.model_copy(update={"session_id": None, "day_of_week": d, "start_period": p, "room_id": rid, "room_code": rooms_by_id[rid].code, "is_locked": True}))
                break
    print(f"SE exact V3 slot kept: {exact_cnt}/{len(se_snaps)}")

    # Now solve ONLY TE-A & TE-B around pinned SE + BE!
    extra_comm = defaultdict(list, {k: list(v) for k, v in be_fac_comms.items()})
    blk_rooms = set(be_rooms)
    for s in adj_se:
        for o in range(s.duration_periods):
            p = s.start_period + o
            blk_rooms.add((s.room_id, s.day_of_week, p))
            for fid in (s.faculty_id, s.secondary_faculty_id):
                if fid:
                    extra_comm[fid].append(
                        SolverFacultyCommitment(faculty_id=fid, commitment_type="BLOCKED_SLOT", day_of_week=s.day_of_week, period_no=p, title="Pinned SE")
                    )

    te_divs = [d for d in v2_in.divisions if d.name in ("TE-A", "TE-B")]
    te_fac = [f.model_copy(update={"commitments": list(f.commitments) + extra_comm.get(f.id, [])}) for f in v2_in.faculty]
    te_reqs = [r for r in v2_in.requirements if r.division_name in ("TE-A", "TE-B")]

    si_te = SolverInput(
        term_name=v2_in.term_name,
        rooms=v2_in.rooms,
        divisions=te_divs,
        groups=[g for g in v2_in.groups if g.division_id in {d.id for d in te_divs}],
        faculty=te_fac,
        room_preferences=v2_in.room_preferences,
        requirements=te_reqs,
        locked_sessions=[],
        baseline_sessions=[s.model_copy(update={"session_id": None, "is_locked": False}) for s in te_snaps],
        blocked_room_slots=sorted(blk_rooms),
        config=SolverConfig(
            random_seed=42,
            max_time_seconds=25,
            num_workers=8,
            perturbation_penalty=5000,
            distribute_practicals=True,
            optimize_lab_utilization=True,
            target_lab_utilization_pct=50.0,
            balance_faculty_workload=True,
        ),
    )
    out_te = solve_timetable(si_te)
    print("TE solve status:", out_te.status, "unsched:", len(out_te.unscheduled), "time:", out_te.solve_time_ms, "ms")
    if out_te.unscheduled:
        print("Retry TE allowing fallback lab rooms...")
        si_te_fb = si_te.model_copy(update={"room_preferences": []})
        out_te = solve_timetable(si_te_fb)
        print("TE fallback status:", out_te.status, "unsched:", len(out_te.unscheduled))

    final_all = adj_se + [s.model_copy(update={"is_locked": False}) for s in out_te.sessions] + be_snaps
    val_in = v2_in.model_copy(update={"locked_sessions": [], "baseline_sessions": final_all})
    val_un = compute_unscheduled_items(val_in, final_all)
    cc = validate_schedule(val_in, final_all, val_un)
    print("FINAL Hard Conflicts:", cc.hard_conflicts)
    print("FINAL Checks:", cc.checks)
    print("FINAL Unscheduled TE/BE:", [(u.division_name, u.subject_name, u.remaining_hours) for u in val_un if u.division_name in ("TE-A", "TE-B", "BE")])
finally:
    db.close()
