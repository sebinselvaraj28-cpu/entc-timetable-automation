import sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path("backend").resolve()))

from ortools.sat.python import cp_model
from app.core.database import SessionLocal
from app.engine.contracts import SolverConfig, SolverFacultyCommitment, SolverInput, SolverSessionSnapshot, SolverTaskRequirement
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

    # Relink PROJ-II requirement id and fix IE B1 room 321 -> free lab (202/204/329/333)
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

    # Clear sync_group_id on MAR/ESDL
    indep_sids = {r.subject_id for r in v2_in.requirements if r.batch_scheduling_mode == "INDEPENDENT"}
    for s in se_snaps:
        if s.subject_id in indep_sids:
            s.sync_group_id = None

    # Build exact SolverInput where:
    # - BE is pinned via blocked_room_slots + commitments (kept 100% verbatim!)
    # - SE uses exact synthetic per-batch requirements matching ONLY the 68 sessions in V3 (no forced extra overflow hours!)
    # - TE uses all mandatory TE requirements!
    be_fac_comms = defaultdict(list)
    be_rooms = set()
    for b in be_snaps:
        for o in range(b.duration_periods):
            p = b.start_period + o
            if p > 6:
                continue
            be_rooms.add((b.room_id, b.day_of_week, p))
            for fid in (b.faculty_id, b.secondary_faculty_id):
                if fid:
                    be_fac_comms[fid].append(
                        SolverFacultyCommitment(faculty_id=fid, commitment_type="BLOCKED_SLOT", day_of_week=b.day_of_week, period_no=p, title="BE Verbatim")
                    )

    # Convert V3 SE sessions into exact task requirements (1 task req per unique (div, subj, session_type, fac, grp) in V3 SE)
    se_req_by_orig = {}
    v3_counts = defaultdict(int)
    v3_sample = {}
    for s in se_snaps:
        k = (s.requirement_id, s.division_id, s.subject_id, s.faculty_id, s.practical_group_id, s.session_type)
        v3_counts[k] += s.duration_periods
        v3_sample[k] = s

    synth_se_reqs = []
    synth_id = 9000
    synth_se_baseline = []
    key_to_synth = {}
    for k, hrs in v3_counts.items():
        orig_req_id, div_id, subj_id, fac_id, grp_id, stype = k
        samp = v3_sample[k]
        orig_r = next((r for r in v2_in.requirements if r.requirement_id == orig_req_id), None)
        synth_id += 1
        key_to_synth[k] = (synth_id, orig_req_id)
        bsize = samp.duration_periods if stype == "PRACTICAL" else 1
        synth_se_reqs.append(
            SolverTaskRequirement(
                requirement_id=synth_id,
                faculty_id=fac_id,
                secondary_faculty_id=samp.secondary_faculty_id,
                display_faculty_code=samp.display_faculty_code,
                attribution_status=samp.attribution_status,
                subject_id=subj_id or 0,
                subject_name=samp.subject_name,
                subject_short_name=samp.subject_short_name,
                division_id=div_id,
                division_name=samp.division_name,
                session_type=stype,
                group_ids=[grp_id] if grp_id else [],
                weekly_hours=hrs,
                block_size=bsize,
                priority_tier=1,
                batch_scheduling_mode=orig_r.batch_scheduling_mode if orig_r else "COORDINATED",
            )
        )
    for s in se_snaps:
        k = (s.requirement_id, s.division_id, s.subject_id, s.faculty_id, s.practical_group_id, s.session_type)
        sid_new, _ = key_to_synth[k]
        synth_se_baseline.append(s.model_copy(update={"session_id": None, "requirement_id": sid_new, "is_locked": False}))

    divs_sete = [d for d in v2_in.divisions if d.name in ("SE-A", "SE-B", "TE-A", "TE-B")]
    fac_with_be = [
        f.model_copy(update={"commitments": list(f.commitments) + be_fac_comms.get(f.id, [])})
        for f in v2_in.faculty
    ]
    te_reqs = [r for r in v2_in.requirements if r.division_name in ("TE-A", "TE-B")]

    # Solve SE (soft-pinned to V3) + TE (soft-seeded to V4) with all 7 labs eligible (fallback labs allowed to eliminate pigeonhole bottlenecks against verbatim BE)
    si = SolverInput(
        term_name=v2_in.term_name,
        rooms=v2_in.rooms,
        divisions=divs_sete,
        groups=[g for g in v2_in.groups if g.division_id in {d.id for d in divs_sete}],
        faculty=fac_with_be,
        room_preferences=[],
        requirements=synth_se_reqs + te_reqs,
        locked_sessions=[],
        baseline_sessions=[s.model_copy(update={"session_id": None, "is_locked": False}) for s in te_snaps],
        soft_pinned_sessions=synth_se_baseline,
        blocked_room_slots=sorted(be_rooms),
        config=SolverConfig(
            random_seed=42,
            max_time_seconds=35,
            num_workers=8,
            perturbation_penalty=5000,
            distribute_practicals=True,
            optimize_lab_utilization=True,
            target_lab_utilization_pct=50.0,
            balance_faculty_workload=True,
        ),
    )

    out = solve_timetable(si)
    print("Status:", out.status, "Time:", out.solve_time_ms, "ms")
    print("Unsched inside solver:", len(out.unscheduled), [(u.division_name, u.subject_name, u.remaining_hours) for u in out.unscheduled])

    # Restore original requirement_ids on SE sessions!
    synth_to_orig = {v[0]: v[1] for v in key_to_synth.values()}
    solved_sete = []
    for s in out.sessions:
        orig_rid = synth_to_orig.get(s.requirement_id, s.requirement_id)
        solved_sete.append(s.model_copy(update={"requirement_id": orig_rid}))

    # Count how many SE sessions stayed in EXACT V3 slot!
    v3_sig = {(s.division_name, s.subject_short_name, s.practical_group_name, s.day_of_week, s.start_period) for s in se_snaps}
    se_kept = [s for s in solved_sete if s.division_name in ("SE-A", "SE-B")]
    kept_cnt = sum(1 for s in se_kept if (s.division_name, s.subject_short_name, s.practical_group_name, s.day_of_week, s.start_period) in v3_sig)
    print(f"SE exact slot preserved: {kept_cnt}/{len(se_snaps)}")

    combined = solved_sete + be_snaps
    val_in = v2_in.model_copy(update={"locked_sessions": [], "baseline_sessions": combined})
    val_un = compute_unscheduled_items(val_in, combined)
    cc = validate_schedule(val_in, combined, val_un)
    print("Combined Hard conflicts:", cc.hard_conflicts)
    print("Combined Unscheduled TE/BE:", [(u.division_name, u.subject_name, u.remaining_hours) for u in val_un if u.division_name in ("TE-A", "TE-B", "BE")])
finally:
    db.close()
