"""Part 8 + V18 BE Verification, SE(V3)+TE(V4)+BE(V2) Consolidation & Safe Cleanup Service."""
from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ortools.sat.python import cp_model
from sqlalchemy.orm import Session

from app.engine.contracts import SolverConfig, SolverFacultyCommitment, SolverInput, SolverSessionSnapshot
from app.engine.solver import solve_timetable
from app.engine.validator import compute_unscheduled_items, validate_schedule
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
from app.models.schedule import (
    ChangeRequest,
    FacultySubstitution,
    ScheduleCommandHistory,
    ScheduleVersion,
    ScheduledSession,
    UnscheduledRequirement,
)
from app.models.system import AuditLog
from app.services.p7_service import ensure_schedule_config
from app.services.scheduler_bridge import build_solver_input_from_db


def create_recoverable_backup(db_path: Path, backup_dir: Path, filename: str | None = None) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    if filename is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"pre_v18_consolidation_v1_v2_v3_v4_{ts}.db"
    dest = backup_dir / filename
    shutil.copy2(db_path, dest)
    return dest


def finalize_be_curriculum_and_batch_modes(db: Session, term_id: int) -> dict:
    """Apply confirmed BE syllabus/batch verification (A3) and break default MAR/ESDL batch grouping."""
    be_div = db.query(Division).filter(Division.term_id == term_id, Division.name == "BE").first()
    if not be_div:
        raise RuntimeError("BE division not found")

    # 1. Confirm MAR & ESDL batch scheduling independence
    for scode in ("AEC-282-ETC", "VSE-281-ETC"):
        s = db.query(Subject).filter(Subject.term_id == term_id, Subject.code == scode).first()
        if s:
            s.batch_scheduling_mode = "INDEPENDENT"

    # 2. Ensure fixed BE practical batches B1, B2, B3 exist and deactivate provisional BE-*-G1 groups
    b_groups: list[PracticalGroup] = []
    for bname in ("B1", "B2", "B3"):
        grp = (
            db.query(PracticalGroup)
            .filter(PracticalGroup.term_id == term_id, PracticalGroup.division_id == be_div.id, PracticalGroup.name == bname)
            .first()
        )
        if not grp:
            grp = PracticalGroup(
                term_id=term_id,
                division_id=be_div.id,
                name=bname,
                group_type="FIXED_BATCH",
                active=True,
                notes="Confirmed BE practical batch",
            )
            db.add(grp)
            db.flush()
        grp.active = True
        b_groups.append(grp)

    for grp in (
        db.query(PracticalGroup)
        .filter(PracticalGroup.term_id == term_id, PracticalGroup.division_id == be_div.id, PracticalGroup.group_type == "OPERATIONAL_GROUP")
        .all()
    ):
        grp.active = False

    b_ids = [g.id for g in b_groups]
    b_ids_json = json.dumps(b_ids)

    # 3. Update BE TeachingRequirements accurately per V2 & BE syllabus verification
    subjs = {s.code: s for s in db.query(Subject).filter(Subject.term_id == term_id).all()}
    be_reqs = (
        db.query(TeachingRequirement)
        .filter(TeachingRequirement.term_id == term_id, TeachingRequirement.division_id == be_div.id)
        .all()
    )
    updated_reqs: list[str] = []
    for req in be_reqs:
        subj = next((s for s in subjs.values() if s.id == req.subject_id), None)
        if not subj:
            continue
        if subj.code == "404197" and req.session_type in ("PROJECT", "THEORY"):
            req.weekly_hours = 1
            req.session_block_size = 1
            req.sessions_per_week = 1
            req.faculty_workload_hours = 1
            req.attribution_status = "CONFIRMED"
            req.verification_status = "CONFIRMED"
            req.is_provisional = False
            req.is_supplementary = False
            req.priority_tier = 1
            req.syllabus_hours = 10
            req.syllabus_diff_flag = True
            req.syllabus_diff_note = (
                "Confirmed 1h Project Stage-II slot (DDK); SPPU 404197 allocates 10 PR (guided hours alongside supplementary Project Phase)."
            )
            updated_reqs.append("PROJ-II:1h:CONFIRMED")
        elif subj.code == "404191E" and req.session_type == "THEORY":
            req.weekly_hours = 4
            req.syllabus_hours = 3
            req.syllabus_diff_flag = True
            req.syllabus_diff_note = "Preserved V2 verified load: 4 TH (SPPU 404191(E) lists 3 TH; +1h delta flagged)"
            req.attribution_status = "CONFIRMED"
            req.verification_status = "CONFIRMED"
            req.is_provisional = False
            req.priority_tier = 1
            updated_reqs.append("MC:4TH:DELTA+1h")
        elif subj.code == "404192D-94" and req.session_type == "THEORY":
            req.weekly_hours = 6
            req.session_block_size = 1
            req.sessions_per_week = 6
            req.faculty_workload_hours = 6
            req.syllabus_hours = 5
            req.syllabus_diff_flag = True
            req.syllabus_diff_note = "Preserved V2 verified load: 6 TH (SPPU 404192(D) 3 TH + 404194 DBM 2 TUT = 5h; +1h delta flagged)"
            req.attribution_status = "CONFIRMED"
            req.verification_status = "CONFIRMED"
            req.is_provisional = False
            req.priority_tier = 1
            updated_reqs.append("DM-DBM:6TH:DELTA+1h")
        elif subj.code == "404190" and req.session_type == "THEORY":
            req.priority_tier = 1
            req.attribution_status = "CONFIRMED"
            req.verification_status = "CONFIRMED"
            req.is_provisional = False
            updated_reqs.append("FOC:3TH:CONFIRMED")
        elif req.session_type == "PRACTICAL" and subj.code in ("404190", "404191E", "404192D-94", "404193"):
            req.target_group_ids_json = b_ids_json
            req.target_group_labels = "B1,B2,B3"
            req.weekly_hours = 2
            req.session_block_size = 2
            req.sessions_per_week = 1
            req.faculty_workload_hours = 6
            req.attribution_status = "CONFIRMED"
            req.verification_status = "CONFIRMED"
            req.is_provisional = False
            req.is_supplementary = False
            req.priority_tier = 1
            req.syllabus_hours = 2
            if subj.code == "404193":
                req.syllabus_diff_flag = True
                req.syllabus_diff_note = "Confirmed B1-B3 practical tutorial batches (6 batch-hrs) mapped from SPPU 404193 I&E (2 Tut)"
            elif subj.code == "404192D-94":
                req.syllabus_diff_flag = True
                req.syllabus_diff_note = "Confirmed B1-B3 practical batches (6 batch-hrs; +2/+1 syllabus delta vs 404194 2 TUT flagged)"
            else:
                req.syllabus_diff_flag = False
                req.syllabus_diff_note = ""
            updated_reqs.append(f"{subj.short_name}:PR:B1-B3:CONFIRMED")

    proj_ph = subjs.get("PROJ-PH")
    if proj_ph:
        for req in be_reqs:
            if req.subject_id == proj_ph.id:
                req.is_supplementary = True
                req.attribution_status = "CONFIRMED"
                req.is_provisional = False

    # Ensure BE I&E practical allows verified Lab 334 (matching V2 timetable so 4-window solver packing never starves on IT labs)
    ie_subj = subjs.get("404193")
    r334 = db.query(Room).filter(Room.code == "334").first()
    if ie_subj and r334:
        from app.models.academic import SubjectRoomPreference

        has_334 = (
            db.query(SubjectRoomPreference)
            .filter(
                SubjectRoomPreference.term_id == term_id,
                SubjectRoomPreference.subject_id == ie_subj.id,
                SubjectRoomPreference.room_id == r334.id,
            )
            .first()
        )
        if not has_334:
            db.add(
                SubjectRoomPreference(
                    term_id=term_id,
                    subject_id=ie_subj.id,
                    subject_keyword=ie_subj.name,
                    room_id=r334.id,
                    priority_rank=3,
                    is_required=False,
                    source="VERIFIED_V2",
                    notes="V2 confirmed I&E B2/B3 practical lab",
                )
            )
            updated_reqs.append("IE:PREF_334")

    db.flush()
    return {"be_batches": b_ids, "updated_reqs": updated_reqs}


def _solve_se_around_verbatim_be(
    se_snaps: list[SolverSessionSnapshot],
    be_snaps: list[SolverSessionSnapshot],
    v2_in: SolverInput,
) -> tuple[list[SolverSessionSnapshot], int]:
    """
    Preserve V3 SE-A & SE-B faithfully while clearing any cross-clash with verbatim V2 BE
    and ensuring <= 4 labs used by (BE + SE) in every afternoon slot so TE-A & TE-B fit 100%.
    """
    rooms_by_id = {r.id: r for r in v2_in.rooms}
    labs = [r for r in v2_in.rooms if r.room_type == "LAB"]
    pref_by_subj: dict[int, list[int]] = {}
    for pref in sorted(v2_in.room_preferences, key=lambda p: p.priority_rank):
        pref_by_subj.setdefault(pref.subject_id, []).append(pref.room_id)
    pref_rank = {(p.subject_id, p.room_id): p.priority_rank for p in v2_in.room_preferences}

    be_fac_comms: dict[int, list[SolverFacultyCommitment]] = defaultdict(list)
    be_rooms: set[tuple[int, int, int]] = set()
    be_lab_count: dict[tuple[int, int], int] = defaultdict(int)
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
                        SolverFacultyCommitment(
                            faculty_id=fid,
                            commitment_type="BLOCKED_SLOT",
                            day_of_week=b.day_of_week,
                            period_no=p,
                            title="BE Verbatim",
                        )
                    )

    m = cp_model.CpModel()
    div_ids = sorted({s.division_id for s in se_snaps})
    x_vars = {}
    slot_fac: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    slot_room: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_slot_whole: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_slot_grp: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    div_slot_any_grp: dict[tuple[int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    slot_lab_units: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
    se_shared_subj_slot: dict[tuple[str, int, int], list[cp_model.IntVar]] = defaultdict(list)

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
                f_bad = False
                for fid in (s.faculty_id, s.secondary_faculty_id):
                    if fid and any(c.day_of_week == d and c.period_no in ps for c in be_fac_comms.get(fid, [])):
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
                    elif s.subject_name:
                        for kw in ("Project Management", "Environmental Awareness", "Entrepreneurship"):
                            if kw.lower() in s.subject_name.lower():
                                se_shared_subj_slot[(kw, d, p)].append(v)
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
    for vlist in se_shared_subj_slot.values():
        if len(vlist) > 1:
            m.Add(sum(vlist) <= 1)
    for (div_id, d, p), wlist in div_slot_whole.items():
        glist = div_slot_any_grp.get((div_id, d, p), [])
        if glist:
            hb = m.NewBoolVar(f"hpr_{div_id}_{d}_{p}")
            m.AddMaxEquality(hb, glist)
            m.Add(sum(wlist) + hb <= 1)

    for d in range(5):
        for sp in (1, 3, 5):
            lvars = slot_lab_units.get((d, sp), [])
            if lvars:
                limit = 4 - be_lab_count.get((d, sp), 0)
                m.Add(sum(lvars) <= max(0, limit))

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

    obj = []
    for (idx, d, p, rid), v in x_vars.items():
        s = se_snaps[idx]
        if d == s.day_of_week and p == s.start_period and rid == s.room_id:
            obj.append(5000 * v)
        elif d == s.day_of_week and p == s.start_period:
            obj.append(4000 * v)
        elif d == s.day_of_week:
            obj.append(300 * v)
        rk = pref_rank.get((s.subject_id or 0, rid))
        if rk is not None:
            obj.append(max(20, 120 - 20 * rk) * v)
    m.Maximize(sum(obj))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = 15
    st = sol.Solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"Unable to place SE around verbatim BE (status={sol.StatusName(st)})")

    adj_se: list[SolverSessionSnapshot] = []
    exact_cnt = 0
    for idx, s in enumerate(se_snaps):
        for (ii, d, p, rid), v in x_vars.items():
            if ii == idx and sol.Value(v) == 1:
                if d == s.day_of_week and p == s.start_period:
                    exact_cnt += 1
                adj_se.append(
                    s.model_copy(
                        update={
                            "session_id": None,
                            "day_of_week": d,
                            "start_period": p,
                            "room_id": rid,
                            "room_code": rooms_by_id[rid].code,
                            "is_locked": False,
                        }
                    )
                )
                break
    return adj_se, exact_cnt


def run_v18_consolidation(
    db: Session,
    *,
    v2_id: int = 43,
    v3_se_id: int = 44,
    v4_te_id: int = 45,
    actor_username: str = "admin",
) -> dict:
    """
    Create Consolidated Master Timetable V3 cleanly from:
      - SE-A & SE-B (V3) with MAR/ESDL separated & minimal BE clash adjustments
      - TE-A & TE-B solved cleanly around pinned SE+BE using V4 TE baseline as soft seed
      - BE verbatim from V2 (v1_org) with finalized BE requirements & valid Lab on IE B1
    """
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).one()
    for bad_code in ("CRS-V17", "ENTC_NONE_TEST"):
        bad_s = db.query(Subject).filter(Subject.term_id == term.id, Subject.code == bad_code).first()
        if bad_s:
            db.query(TeachingRequirement).filter(TeachingRequirement.subject_id == bad_s.id).delete()
            db.delete(bad_s)
    db.flush()

    be_report = finalize_be_curriculum_and_batch_modes(db, term.id)
    ensure_schedule_config(db, term.id)

    v2_in = build_solver_input_from_db(db, term.id, base_version_id=v2_id, locked_only=False)
    v3_in = build_solver_input_from_db(db, term.id, base_version_id=v3_se_id, locked_only=False)
    v4_in = build_solver_input_from_db(db, term.id, base_version_id=v4_te_id, locked_only=False)

    raw_be_snaps = [s.model_copy() for s in v2_in.baseline_sessions if s.division_name == "BE"]
    raw_se_snaps = [s.model_copy() for s in v3_in.baseline_sessions if s.division_name in ("SE-A", "SE-B")]
    raw_te_snaps = [s.model_copy() for s in v4_in.baseline_sessions if s.division_name in ("TE-A", "TE-B")]

    rooms_by_id = {r.id: r for r in v2_in.rooms}
    labs = [r for r in v2_in.rooms if r.room_type == "LAB"]
    pref_by_subj: dict[int, list[int]] = {}
    for pref in sorted(v2_in.room_preferences, key=lambda p: p.priority_rank):
        pref_by_subj.setdefault(pref.subject_id, []).append(pref.room_id)
    be_busy_room = {(b.room_id, b.day_of_week, b.start_period + o) for b in raw_be_snaps for o in range(b.duration_periods)}

    reqs_by_key = {(r.subject_id, r.session_type): r.requirement_id for r in v2_in.requirements if r.division_name == "BE"}
    indep_subj_ids = {r.subject_id for r in v2_in.requirements if r.batch_scheduling_mode == "INDEPENDENT"}

    for b in raw_be_snaps:
        b.session_id = None
        b.is_provisional = False
        b.attribution_status = "CONFIRMED"
        rm = rooms_by_id.get(b.room_id)
        if b.session_type == "PRACTICAL" and rm and rm.room_type != "LAB":
            for rid in pref_by_subj.get(b.subject_id or 0, []) + [lb.id for lb in labs]:
                if not any((rid, b.day_of_week, b.start_period + o) in be_busy_room for o in range(b.duration_periods)):
                    b.room_id = rid
                    b.room_code = rooms_by_id[rid].code
                    for o in range(b.duration_periods):
                        be_busy_room.add((rid, b.day_of_week, b.start_period + o))
                    break
        if b.subject_short_name == "PROJ-II" or "Project Phase-II" in (b.subject_name or ""):
            proj2_r = next((r for r in v2_in.requirements if r.division_name == "BE" and (r.subject_id == b.subject_id or r.subject_short_name == "PROJ-II")), None)
            if proj2_r:
                b.requirement_id = proj2_r.requirement_id
                b.subject_id = proj2_r.subject_id
        elif b.subject_short_name == "Project Phase" or b.session_type == "PROJECT":
            b.notes = "[SUPPLEMENTARY] Optional guided BE Project Phase hours"
        elif b.start_period == 7:
            b.notes = "[P7_AUTHORIZED] Preserved BE P7 Activity"
            b.allow_p7_slot = True

    for s in raw_se_snaps:
        if s.subject_id in indep_subj_ids:
            s.sync_group_id = None

    adj_se_snaps, se_kept_cnt = _solve_se_around_verbatim_be(raw_se_snaps, raw_be_snaps, v2_in)

    extra_fac_comm: dict[int, list[SolverFacultyCommitment]] = defaultdict(list)
    blocked_room_slots: set[tuple[int, int, int]] = set()
    for s in adj_se_snaps + raw_be_snaps:
        for off in range(s.duration_periods):
            p = s.start_period + off
            if p > 6:
                continue
            blocked_room_slots.add((s.room_id, s.day_of_week, p))
            for fid in (s.faculty_id, s.secondary_faculty_id):
                if fid is not None:
                    extra_fac_comm[fid].append(
                        SolverFacultyCommitment(
                            faculty_id=fid,
                            commitment_type="BLOCKED_SLOT",
                            day_of_week=s.day_of_week,
                            period_no=p,
                            title=f"Pinned {s.division_name}",
                        )
                    )

    te_faculty = [
        f.model_copy(update={"commitments": list(f.commitments) + extra_fac_comm.get(f.id, [])})
        for f in v2_in.faculty
    ]
    te_divisions = [d for d in v2_in.divisions if d.name in ("TE-A", "TE-B")]
    te_reqs = [r for r in v2_in.requirements if r.division_name in ("TE-A", "TE-B")]
    te_baseline = [s.model_copy(update={"session_id": None, "is_locked": False}) for s in raw_te_snaps]

    solver_input = SolverInput(
        term_name=v2_in.term_name,
        rooms=v2_in.rooms,
        divisions=te_divisions,
        groups=[g for g in v2_in.groups if g.division_id in {d.id for d in te_divisions}],
        faculty=te_faculty,
        room_preferences=v2_in.room_preferences,
        requirements=te_reqs,
        locked_sessions=[],
        baseline_sessions=te_baseline,
        blocked_room_slots=sorted(blocked_room_slots),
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

    out = solve_timetable(solver_input)
    if out.unscheduled:
        out = solve_timetable(solver_input.model_copy(update={"room_preferences": []}))

    te_snaps = [s for s in out.sessions if s.division_name in ("TE-A", "TE-B")]
    final_snaps = adj_se_snaps + te_snaps + raw_be_snaps

    val_check_in = v2_in.model_copy(update={"locked_sessions": [], "baseline_sessions": final_snaps})
    val_unsched = compute_unscheduled_items(val_check_in, final_snaps)
    cross_check = validate_schedule(val_check_in, final_snaps, val_unsched)
    if cross_check.hard_conflicts:
        raise RuntimeError(f"Consolidation produced hard conflicts: {cross_check.hard_conflicts}")
    te_be_unsched = [u for u in val_unsched if u.division_name in ("TE-A", "TE-B", "BE")]
    if te_be_unsched:
        raise RuntimeError(f"Consolidation left unscheduled TE/BE mandatory hours: {[u.model_dump() for u in te_be_unsched]}")

    # Sync BE P7 activities cleanly with SpecialActivity table
    be_div_id = next(d.id for d in v2_in.divisions if d.name == "BE")
    p7_slots = {
        ts.day_of_week: ts
        for ts in db.query(TimeSlot).filter(TimeSlot.term_id == term.id, TimeSlot.period_no == 7).all()
    }
    for b in raw_be_snaps:
        if b.start_period == 7 and b.day_of_week in p7_slots:
            ts = p7_slots[b.day_of_week]
            act = (
                db.query(SpecialActivity)
                .filter(SpecialActivity.term_id == term.id, SpecialActivity.division_id == be_div_id, SpecialActivity.time_slot_id == ts.id)
                .first()
            )
            lbl = b.custom_label or b.subject_short_name or "ACTIVITY"
            if act:
                act.title = lbl
            else:
                db.add(SpecialActivity(term_id=term.id, division_id=be_div_id, time_slot_id=ts.id, title=lbl))

    # Clean up stale provisional/test versions AFTER backup, leaving ONLY V1, V2 (v1_org), and Consolidated V3
    drop_ids = [
        old_v.id
        for old_v in db.query(ScheduleVersion).filter(ScheduleVersion.term_id == term.id).all()
        if old_v.id not in (42, 43)
    ]
    if drop_ids:
        db.query(ChangeRequest).filter(
            (ChangeRequest.base_version_id.in_(drop_ids)) | (ChangeRequest.candidate_version_id.in_(drop_ids))
        ).delete(synchronize_session=False)
        db.query(FacultySubstitution).filter(FacultySubstitution.version_id.in_(drop_ids)).delete(synchronize_session=False)
        db.query(ScheduleCommandHistory).filter(ScheduleCommandHistory.version_id.in_(drop_ids)).delete(synchronize_session=False)
        db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id.in_(drop_ids)).delete(synchronize_session=False)
        db.query(ScheduledSession).filter(ScheduledSession.version_id.in_(drop_ids)).delete(synchronize_session=False)
        db.query(ScheduleVersion).filter(ScheduleVersion.parent_version_id.in_(drop_ids)).update(
            {ScheduleVersion.parent_version_id: None}, synchronize_session=False
        )
        db.query(ScheduleVersion).filter(ScheduleVersion.id.in_(drop_ids)).delete(synchronize_session=False)
    db.flush()

    v1_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == 42).first()
    v2_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == 43).first()
    if v1_row:
        v1_row.status = "ARCHIVED"
    if v2_row:
        v2_row.status = "DRAFT"

    all_reqs = [r for r in v2_in.requirements if r.division_name in ("SE-A", "SE-B", "TE-A", "TE-B", "BE")]
    v3_ver = ScheduleVersion(
        term_id=term.id,
        version_number=3,
        name="Consolidated Master Timetable v3",
        status="PUBLISHED",
        version_type="STANDARD",
        is_approved=True,
        parent_version_id=43,
        solver_status=out.status,
        objective_score=out.objective_score,
        solve_time_ms=out.solve_time_ms,
        total_required_hours=sum(r.weekly_hours * max(1, len(r.group_ids)) for r in all_reqs if not r.is_excluded and not r.is_supplementary),
        total_scheduled_hours=sum(s.duration_periods for s in final_snaps if s.start_period <= 6),
        total_unscheduled_hours=sum(u.remaining_hours for u in val_unsched),
        hard_conflicts_count=0,
        validation_summary_json=cross_check.model_dump_json(),
        created_by=actor_username,
    )
    db.add(v3_ver)
    db.flush()

    for s in final_snaps:
        db.add(
            ScheduledSession(
                version_id=v3_ver.id,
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
                is_provisional=False if s.division_name == "BE" else s.is_provisional,
                attribution_status="CONFIRMED" if s.division_name == "BE" else s.attribution_status,
                sync_group_id=s.sync_group_id,
                split_group_id=s.split_group_id,
                split_part_index=s.split_part_index,
                custom_label=s.custom_label,
                notes=s.notes or "",
            )
        )

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=actor_username,
            actor_role="ADMIN",
            action="V18_CONSOLIDATE_V3",
            entity_type="ScheduleVersion",
            entity_id=str(v3_ver.id),
            details_json=json.dumps(
                {
                    "se_sessions": len(adj_se_snaps),
                    "se_exact_slots_preserved": se_kept_cnt,
                    "te_sessions": len(te_snaps),
                    "be_sessions": len(raw_be_snaps),
                    "hard_conflicts": 0,
                    "be_updates": be_report["updated_reqs"],
                }
            ),
        )
    )
    db.commit()
    return {
        "consolidated_version_id": v3_ver.id,
        "version_number": v3_ver.version_number,
        "name": v3_ver.name,
        "status": v3_ver.status,
        "total_sessions": len(final_snaps),
        "se_sessions": len(adj_se_snaps),
        "se_exact_slots_preserved": se_kept_cnt,
        "te_sessions": len(te_snaps),
        "be_sessions": len(raw_be_snaps),
        "hard_conflicts": len(cross_check.hard_conflicts),
        "unscheduled_te_be": len(te_be_unsched),
        "be_updates": be_report["updated_reqs"],
    }
