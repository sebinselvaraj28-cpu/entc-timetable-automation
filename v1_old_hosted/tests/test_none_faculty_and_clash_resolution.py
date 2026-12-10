"""Comprehensive tests for External 'NONE' Faculty Placeholder & Classroom Clash Resolution."""
from __future__ import annotations

from contextlib import closing
import io
import sqlite3
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import get_db
from app.engine.contracts import SolverConfig
from app.engine.solver import solve_timetable
import app.main as main_mod
from app.main import app
from app.models.loadsheet import TeachingRequirement
from app.services.scheduler_bridge import build_solver_input_from_db

REPO_ROOT = Path(__file__).resolve().parents[1]


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def env_ctx(tmp_path_factory):
    """Run all API & DB mutations against an isolated temp SQLite copy of live timetable.db."""
    src_db = REPO_ROOT / "backend" / "timetable.db"
    tmp_db = tmp_path_factory.mktemp("none_clash_db") / "work_timetable.db"
    with closing(sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)) as src, closing(sqlite3.connect(tmp_db)) as dst:
        src.backup(dst)
        # Ensure deterministic pre-existing TUE P3/P4 Room 325 clash in isolated tmp_db copy of v1_org
        v2_row = dst.execute("SELECT id FROM schedule_versions WHERE name='v1_org'").fetchone()
        r325_row = dst.execute("SELECT id FROM rooms WHERE code='325'").fetchone()
        seb_row = dst.execute("SELECT id FROM divisions WHERE name='SE-B'").fetchone()
        if v2_row and r325_row and seb_row:
            dst.execute(
                "UPDATE scheduled_sessions SET room_id = ? WHERE version_id = ? AND division_id = ? AND day_of_week = 1 AND start_period IN (3, 4)",
                (r325_row[0], v2_row[0], seb_row[0]),
            )
            dst.commit()

    test_engine = create_engine(
        f"sqlite:///{tmp_db}",
        connect_args={"check_same_thread": False},
        future=True,
        pool_pre_ping=True,
    )

    @event.listens_for(test_engine, "connect")
    def _set_pragmas(dbapi_connection, _connection_record) -> None:
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    orig_init = main_mod.init_database
    main_mod.init_database = lambda: None
    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)
        token = _login(client, "admin", "admin123")
        yield {"client": client, "headers": _headers(token), "Session": TestSession}
        client.close()
    finally:
        app.dependency_overrides.clear()
        main_mod.init_database = orig_init
        test_engine.dispose()


def _find_movable_session_and_free_slot(projection: dict) -> tuple[dict, int, int, int]:
    """Find an unlocked non-Room-325 session and a genuinely conflict-free target (day, period, room_id)."""
    sessions = projection["sessions"]
    classrooms = [r for r in projection["rooms"] if r["room_type"] == "CLASSROOM"]
    for s in sessions:
        if s["is_locked"] or s["session_type"] == "PRACTICAL" or s["duration_periods"] != 1 or s["room_code"] == "325":
            continue
        for d in range(5):
            for p in range(1, 8):
                div_busy = any(
                    x["id"] != s["id"]
                    and x["division_id"] == s["division_id"]
                    and x["day_of_week"] == d
                    and x["start_period"] <= p < x["start_period"] + x["duration_periods"]
                    for x in sessions
                )
                fac_busy = s["faculty_id"] is not None and any(
                    x["id"] != s["id"]
                    and (x["faculty_id"] == s["faculty_id"] or x["secondary_faculty_id"] == s["faculty_id"])
                    and x["day_of_week"] == d
                    and x["start_period"] <= p < x["start_period"] + x["duration_periods"]
                    for x in sessions
                )
                if div_busy or fac_busy:
                    continue
                for rm in classrooms:
                    if d == s["day_of_week"] and p == s["start_period"] and rm["id"] == s["room_id"]:
                        continue
                    rm_busy = any(
                        x["id"] != s["id"]
                        and x["room_id"] == rm["id"]
                        and x["day_of_week"] == d
                        and x["start_period"] <= p < x["start_period"] + x["duration_periods"]
                        for x in sessions
                    )
                    if not rm_busy:
                        return s, d, p, rm["id"]
    raise AssertionError("Expected at least one movable session with a conflict-free slot")


def test_01_none_faculty_subject_creation_placement_and_hours(env_ctx):
    """NONE appears as external placeholder, counts toward subject/division hours, and spawns zero extra sessions."""
    client: TestClient = env_ctx["client"]
    hdrs = env_ctx["headers"]

    # Check NONE is not an ENTC Faculty DB row
    fac_res = client.get("/api/v1/faculty", headers=hdrs)
    assert fac_res.status_code == 200
    assert all(f["code"].upper() != "NONE" for f in fac_res.json()["faculty"])

    meta = client.get("/api/v1/timetable/versions", headers=hdrs).json()
    versions = meta["versions"]
    v1 = next((v for v in versions if v["status"] == "PUBLISHED"), versions[0])
    proj_base = client.get(f"/api/v1/timetable/versions/{v1['id']}", headers=hdrs).json()
    divs = {d["name"]: d for d in proj_base["divisions"]}
    rooms_by_code = {r["code"]: r for r in proj_base["rooms"]}
    se_a = divs["SE-A"]
    se_b = divs["SE-B"]
    se_a_home_id = rooms_by_code["326"]["id"]
    se_b_home_id = rooms_by_code["325"]["id"]

    # Create external subject via Subject Manager API using NONE
    subj_res = client.post(
        "/api/v1/curriculum/subjects",
        headers=hdrs,
        json={
            "code": "ENTC_NONE_TEST",
            "name": "External Placement Readiness",
            "short_name": "EPR",
            "year_level": "SE",
            "subject_kind": "TRAINING",
            "category": "TRAINING",
            "is_compulsory": False,
            "preferred_periods": [7],
            "assignments": [
                {
                    "division_id": se_a["id"],
                    "faculty_id": None,
                    "display_faculty_code": "NONE",
                    "lec_hours": 1,
                    "pr_hours": 0,
                    "tut_hours": 0,
                },
                {
                    "division_id": se_b["id"],
                    "faculty_id": None,
                    "display_faculty_code": "NONE",
                    "lec_hours": 1,
                    "pr_hours": 0,
                    "tut_hours": 0,
                },
            ],
        },
    )
    assert subj_res.status_code == 200, subj_res.text

    # Subject Manager lists External / Non-Department Faculty & zero faculty workload
    mgr_res = client.get("/api/v1/curriculum/subjects", headers=hdrs).json()
    created_subj = next(s for s in mgr_res["subjects"] if s["code"] == "ENTC_NONE_TEST")
    assert all(r["faculty_id"] is None and r["faculty_code"] == "NONE" for r in created_subj["requirements"])
    assert all(r["faculty_name"] == "External / Non-Department Faculty" for r in created_subj["requirements"])

    with env_ctx["Session"]() as db:
        req_rows = db.query(TeachingRequirement).filter(TeachingRequirement.subject_id == created_subj["id"]).all()
        assert len(req_rows) == 2
        assert all(r.faculty_id is None and r.display_faculty_code == "NONE" for r in req_rows)
        assert all(r.weekly_hours == 1 and r.faculty_workload_hours == 0 for r in req_rows)

        # Verify solver generates ONLY exact requested hours for NONE (no automatic extra sessions!)
        solver_in = build_solver_input_from_db(db, term_id=1, locked_only=False)
        solver_in.requirements = [r for r in solver_in.requirements if r.subject_id == created_subj["id"]]
        solver_in.config = SolverConfig(max_time_seconds=5, num_workers=2)
        out = solve_timetable(solver_in)
        assert len(out.sessions) == 2
        assert all(s.faculty_id is None and s.display_faculty_code == "NONE" for s in out.sessions)
        assert all(m.code.upper() != "NONE" for m in out.occupancy.faculty_metrics)

    # Create a blank working draft, place NONE training blocks simultaneously for SE-A & SE-B (no faculty clash!)
    blank = client.post("/api/v1/timetable/versions/blank", headers=hdrs, json={"name": "NONE Test Blank"}).json()
    blank_id = blank["version"]["id"]
    se_a_req = next(r for r in created_subj["requirements"] if r["division_id"] == se_a["id"])
    se_b_req = next(r for r in created_subj["requirements"] if r["division_id"] == se_b["id"])

    p_a = client.post(
        f"/api/v1/timetable/versions/{blank_id}/place-block",
        headers=hdrs,
        json={
            "requirement_id": se_a_req["id"],
            "division_id": se_a["id"],
            "subject_id": created_subj["id"],
            "session_type": "TRAINING",
            "target_day": 0,
            "target_period": 7,
            "room_id": se_a_home_id,
            "faculty_id": None,
            "display_faculty_code": "NONE",
            "allow_p7": True,
            "dry_run": False,
        },
    )
    assert p_a.status_code == 200, p_a.text

    # Simultaneous session with NONE on SE-B must NOT raise FACULTY_CONFLICT!
    p_b = client.post(
        f"/api/v1/timetable/versions/{blank_id}/place-block",
        headers=hdrs,
        json={
            "requirement_id": se_b_req["id"],
            "division_id": se_b["id"],
            "subject_id": created_subj["id"],
            "session_type": "TRAINING",
            "target_day": 0,
            "target_period": 7,
            "room_id": se_b_home_id,
            "faculty_id": None,
            "display_faculty_code": "NONE",
            "allow_p7": True,
            "dry_run": False,
        },
    )
    assert p_b.status_code == 200, p_b.text
    proj_blank = p_b.json()["projection"]

    placed_sessions = [s for s in proj_blank["sessions"] if s["subject_id"] == created_subj["id"]]
    assert len(placed_sessions) == 2
    assert all(s["faculty_id"] is None and s["display_faculty_code"] == "NONE" for s in placed_sessions)
    p7_map = proj_blank["divisions"][0].get("p7_activities", {})
    assert any("(NONE)" in str(v) for v in p7_map.values()) or any(
        "(NONE)" in s.get("label", "") for s in placed_sessions
    )
    assert not any(n["rule_code"] == "FACULTY_CONFLICT" for n in proj_blank["cross_check"]["notifications"])


def test_02_none_faculty_reassignment_and_exclusion_from_workloads_and_exports(env_ctx):
    """NONE works in /move and PATCH /sessions, never enters workloads/availability/faculty sheets."""
    client: TestClient = env_ctx["client"]
    hdrs = env_ctx["headers"]

    versions = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    base_v = next((v for v in versions if v["status"] == "PUBLISHED"), versions[0])
    dup = client.post(f"/api/v1/timetable/versions/{base_v['id']}/duplicate", headers=hdrs, json={"name": "NONE Edit Draft"}).json()
    vid = dup["version"]["id"]
    proj = dup

    # Pick an unlocked SE-A theory lecture and reassign it to NONE via /move
    target = next(
        s for s in proj["sessions"]
        if s["division_name"] == "SE-A" and s["session_type"] == "THEORY" and not s["is_locked"]
    )
    mv = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": target["id"],
            "day_of_week": target["day_of_week"],
            "start_period": target["start_period"],
            "faculty_id": None,
            "display_faculty_code": "NONE",
            "allow_cascade": False,
            "dry_run": False,
        },
    )
    assert mv.status_code == 200, mv.text
    mv_proj = mv.json()["projection"]
    updated = next(s for s in mv_proj["sessions"] if s["id"] == target["id"])
    assert updated["faculty_id"] is None
    assert updated["display_faculty_code"] == "NONE"
    assert "(NONE)" in updated["label"]

    # Pick an unlocked SE-B theory lecture and reassign to NONE via PATCH /sessions/{id}
    target2 = next(
        s for s in mv_proj["sessions"]
        if s["division_name"] == "SE-B" and s["session_type"] == "THEORY" and not s["is_locked"]
    )
    pt = client.patch(
        f"/api/v1/timetable/sessions/{target2['id']}",
        headers=hdrs,
        json={"faculty_id": None, "display_faculty_code": "NONE"},
    )
    assert pt.status_code == 200, pt.text
    pt_proj = pt.json()
    updated2 = next(s for s in pt_proj["sessions"] if s["id"] == target2["id"])
    assert updated2["faculty_id"] is None
    assert updated2["display_faculty_code"] == "NONE"

    # Workload metrics & faculty management must exclude NONE entirely
    fac_metrics = pt_proj["occupancy"]["faculty_metrics"]
    assert all(m["code"].upper() != "NONE" for m in fac_metrics)
    mgmt = client.get(f"/api/v1/faculty/management?version_id={vid}", headers=hdrs).json()
    assert all(f["code"].upper() != "NONE" for f in mgmt["profiles"])
    assert all(f["code"].upper() != "NONE" for f in pt_proj["faculty"])

    # Consolidated faculty Excel export must NOT create any sheet/section for NONE, while division sheet displays NONE legend
    exp_fac = client.get(f"/api/v1/timetable/versions/{vid}/export/faculty/consolidated", headers=hdrs)
    assert exp_fac.status_code == 200
    wb_fac = openpyxl.load_workbook(io.BytesIO(exp_fac.content))
    assert not any("NONE" in sheet.upper() for sheet in wb_fac.sheetnames)
    fac_sheet_text = "\n".join(str(cell.value or "") for ws in wb_fac.worksheets for row in ws.iter_rows() for cell in row)
    assert "External / Non-Department Faculty" not in fac_sheet_text

    se_a_id = next(d["id"] for d in pt_proj["divisions"] if d["name"] == "SE-A")
    exp_div = client.get(f"/api/v1/timetable/versions/{vid}/export/division/{se_a_id}", headers=hdrs)
    assert exp_div.status_code == 200
    wb_div = openpyxl.load_workbook(io.BytesIO(exp_div.content))
    div_text = "\n".join(str(cell.value or "") for row in wb_div.active.iter_rows() for cell in row)
    assert "NONE" in div_text
    assert "External / Non-Department Faculty" in div_text


def test_03_preexisting_room_325_clash_allows_unrelated_edits_and_blocks_new_clashes(env_ctx):
    """Proposed-state validation detects TUE P4 Room 325 clash, allows unrelated edits, rejects newly introduced clashes."""
    client: TestClient = env_ctx["client"]
    hdrs = env_ctx["headers"]

    versions = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v1_org = next(v for v in versions if v["name"] == "v1_org")
    org_proj = client.get(f"/api/v1/timetable/versions/{v1_org['id']}", headers=hdrs).json()

    # Confirm the exact reported Room 325 clash on TUE P4 exists in v1_org
    room325_p4_msgs = [
        m for m in org_proj["cross_check"]["hard_conflicts"]
        if "325" in m and "TUE P4" in m and "SE-A:ESD" in m and "SE-B:OOPS" in m
    ]
    assert room325_p4_msgs, f"Expected TUE P4 Room 325 clash in v1_org, got {org_proj['cross_check']['hard_conflicts']}"

    # Duplicate v1_org so original imported baseline stays untouched
    dup = client.post(f"/api/v1/timetable/versions/{v1_org['id']}/duplicate", headers=hdrs, json={"name": "v1_org Repair Copy"}).json()
    vid = dup["version"]["id"]
    proj = dup

    # 1. Moving an UNRELATED unlocked session to a free slot must SUCCEED despite Room 325 clashes!
    rel_sess, free_d, free_p, free_room_id = _find_movable_session_and_free_slot(proj)
    dry_rel = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": rel_sess["id"],
            "day_of_week": free_d,
            "start_period": free_p,
            "room_id": free_room_id,
            "allow_cascade": False,
            "dry_run": True,
        },
    ).json()["validation"]
    assert dry_rel["allowed"] is True
    assert len(dry_rel["pre_existing_conflicts"]) >= 2
    assert dry_rel["newly_introduced_conflicts"] == []

    # PATCH /sessions/{id} also succeeds when introducing zero new clashes
    ok_patch = client.patch(
        f"/api/v1/timetable/sessions/{rel_sess['id']}",
        headers=hdrs,
        json={"day_of_week": free_d, "start_period": free_p, "room_id": free_room_id},
    )
    assert ok_patch.status_code == 200, ok_patch.text

    # 2. Moving into an OCCUPIED slot directly (without cascade) introduces a NEW conflict -> MUST be rejected (409)!
    occupied_se_a = next(
        s for s in ok_patch.json()["sessions"]
        if s["division_name"] == "SE-A" and s["session_type"] == "THEORY" and not s["is_locked"] and s["start_period"] <= 6
    )
    another_se_a = next(
        s for s in ok_patch.json()["sessions"]
        if s["division_name"] == "SE-A" and s["id"] != occupied_se_a["id"] and s["start_period"] <= 6
        and not (s["day_of_week"] == occupied_se_a["day_of_week"] and s["start_period"] == occupied_se_a["start_period"])
    )
    bad_dry = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": occupied_se_a["id"],
            "day_of_week": another_se_a["day_of_week"],
            "start_period": another_se_a["start_period"],
            "allow_cascade": False,
            "dry_run": True,
        },
    ).json()["validation"]
    assert bad_dry["allowed"] is False
    assert bad_dry["status"] == "RED"
    assert len(bad_dry["newly_introduced_conflicts"]) >= 1

    bad_commit = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": occupied_se_a["id"],
            "day_of_week": another_se_a["day_of_week"],
            "start_period": another_se_a["start_period"],
            "allow_cascade": False,
            "dry_run": False,
        },
    )
    assert bad_commit.status_code == 409


def test_04_manual_classroom_reassignment_resolves_tue_p4_se_a_esd_vs_se_b_oops(env_ctx):
    """Manual editor can reassign SE-B: OOPS to compatible free classroom (321) even while TUE P3 pre-exists."""
    client: TestClient = env_ctx["client"]
    hdrs = env_ctx["headers"]

    versions = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v1_org = next(v for v in versions if v["name"] == "v1_org")
    dup = client.post(f"/api/v1/timetable/versions/{v1_org['id']}/duplicate", headers=hdrs, json={"name": "Manual Fix Room325"}).json()
    vid = dup["version"]["id"]
    proj = dup

    rooms_by_code = {r["code"]: r for r in proj["rooms"]}
    room321 = rooms_by_code["321"]
    oops_sess = next(
        s for s in proj["sessions"]
        if s["division_name"] == "SE-B" and s["subject_short_name"] == "OOPS" and s["day_of_week"] == 1 and s["start_period"] == 4
    )

    # Dry-run moving SE-B: OOPS to free Classroom 321 on TUE P4
    dry = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": oops_sess["id"],
            "day_of_week": 1,
            "start_period": 4,
            "room_id": room321["id"],
            "allow_cascade": False,
            "dry_run": True,
        },
    )
    assert dry.status_code == 200, dry.text
    val = dry.json()["validation"]
    assert val["allowed"] is True
    assert val["newly_introduced_conflicts"] == []
    assert any("TUE P4" in rc["explanation"] and "325" in rc["explanation"] for rc in val["resolved_conflicts"])
    assert any("TUE P3" in pe["explanation"] and "325" in pe["explanation"] for pe in val["pre_existing_conflicts"])

    # Commit the classroom reassignment
    applied = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": oops_sess["id"],
            "day_of_week": 1,
            "start_period": 4,
            "room_id": room321["id"],
            "allow_cascade": False,
            "dry_run": False,
        },
    )
    assert applied.status_code == 200, applied.text
    new_proj = applied.json()["projection"]

    # TUE P4 Room 325 clash must be genuinely gone!
    assert not any("325" in m and "TUE P4" in m for m in new_proj["cross_check"]["hard_conflicts"])
    reloaded_oops = next(s for s in new_proj["sessions"] if s["id"] == oops_sess["id"])
    assert reloaded_oops["room_code"] == "321"
    assert reloaded_oops["day_of_week"] == 1 and reloaded_oops["start_period"] == 4


def test_05_auto_resolve_clash_flexible_rooms_locks_unrelated_stability_and_persistence(env_ctx):
    """Resolve-conflict reassigns compatible classrooms, preserves locks & unrelated slots, and persists on reload."""
    client: TestClient = env_ctx["client"]
    hdrs = env_ctx["headers"]

    versions = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v1_org = next(v for v in versions if v["name"] == "v1_org")
    dup = client.post(f"/api/v1/timetable/versions/{v1_org['id']}/duplicate", headers=hdrs, json={"name": "Auto Resolve Room325"}).json()
    vid = dup["version"]["id"]
    proj = dup

    esd_sess = next(
        s for s in proj["sessions"]
        if s["division_name"] == "SE-A" and s["subject_short_name"] == "ESD" and s["day_of_week"] == 1 and s["start_period"] == 3
    )
    oops_sess = next(
        s for s in proj["sessions"]
        if s["division_name"] == "SE-B" and s["subject_short_name"] == "OOPS" and s["day_of_week"] == 1 and s["start_period"] == 4
    )
    tue_p4_notif = next(
        n for n in proj["cross_check"]["notifications"]
        if n["severity"] == "RED" and n["room_code"] == "325" and n["day_of_week"] == 1 and n["start_period"] == 4
    )

    # Case A: Both unlocked -> auto-resolve fixes TUE P4 clash via flexible classroom reassignment
    dry_res = client.post(
        f"/api/v1/timetable/versions/{vid}/resolve-conflict",
        headers=hdrs,
        json={"session_ids": tue_p4_notif["affected_session_ids"], "dry_run": True},
    )
    assert dry_res.status_code == 200, dry_res.text
    dry_val = dry_res.json()["validation"]
    assert dry_val["allowed"] is True
    assert dry_val["cascade_moved_count"] >= 1
    assert any("325" in rc["explanation"] for rc in dry_val["resolved_conflicts"])

    apply_res = client.post(
        f"/api/v1/timetable/versions/{vid}/resolve-conflict",
        headers=hdrs,
        json={"session_ids": tue_p4_notif["affected_session_ids"], "dry_run": False},
    )
    assert apply_res.status_code == 200, apply_res.text
    after_proj = apply_res.json()["projection"]
    assert not any("325" in m and "TUE P4" in m for m in after_proj["cross_check"]["hard_conflicts"])

    # Unrelated BE/TE allocations must remain completely unchanged
    orig_map = {s["id"]: (s["day_of_week"], s["start_period"], s["room_id"]) for s in proj["sessions"]}
    after_map = {s["id"]: (s["day_of_week"], s["start_period"], s["room_id"]) for s in after_proj["sessions"]}
    changed_ids = [sid for sid in orig_map if orig_map[sid] != after_map[sid]]
    assert set(changed_ids).issubset(set(tue_p4_notif["affected_session_ids"]))

    # Case B: Undo, LOCK SE-A: ESD, then auto-resolve -> locked SE-A: ESD stays in Room 325 & SE-B: OOPS moves!
    undo_res = client.post(f"/api/v1/timetable/versions/{vid}/undo", headers=hdrs)
    assert undo_res.status_code == 200

    lock_res = client.post(
        f"/api/v1/timetable/versions/{vid}/lock",
        headers=hdrs,
        json={"session_ids": [esd_sess["id"]], "locked": True, "include_coordinated": False},
    )
    assert lock_res.status_code == 200

    resolve_locked = client.post(
        f"/api/v1/timetable/versions/{vid}/resolve-conflict",
        headers=hdrs,
        json={"session_ids": [esd_sess["id"], oops_sess["id"]], "dry_run": False},
    )
    assert resolve_locked.status_code == 200, resolve_locked.text
    locked_proj = resolve_locked.json()["projection"]

    # Locked session must remain completely untouched
    locked_esd_after = next(s for s in locked_proj["sessions"] if s["id"] == esd_sess["id"])
    assert (locked_esd_after["day_of_week"], locked_esd_after["start_period"], locked_esd_after["room_code"]) == (1, 3, "325")
    assert locked_esd_after["is_locked"] is True

    # SE-B: OOPS must have moved to a free compatible classroom, genuinely eliminating the TUE P4 Room 325 clash
    oops_after = next(s for s in locked_proj["sessions"] if s["id"] == oops_sess["id"])
    assert oops_after["room_code"] != "325"
    assert not any("325" in m and "TUE P4" in m for m in locked_proj["cross_check"]["hard_conflicts"])

    # Case C: Verify persistence on fresh GET reload from SQLite
    reloaded = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs)
    assert reloaded.status_code == 200
    rel_proj = reloaded.json()
    assert not any("325" in m and "TUE P4" in m for m in rel_proj["cross_check"]["hard_conflicts"])
    rel_oops = next(s for s in rel_proj["sessions"] if s["id"] == oops_sess["id"])
    assert rel_oops["room_code"] == oops_after["room_code"]

    # Case D: Verify cascading move (allow_cascade=True) works on the conflicted draft without choking on P7/unrelated clashes
    cascade_candidate = next(
        s for s in rel_proj["sessions"]
        if s["division_name"] == "SE-B" and s["session_type"] == "THEORY" and not s["is_locked"] and s["start_period"] <= 6
    )
    target_occupied = next(
        s for s in rel_proj["sessions"]
        if s["division_name"] == "SE-B" and s["session_type"] == "THEORY" and s["id"] != cascade_candidate["id"] and s["start_period"] <= 6
        and not (s["day_of_week"] == cascade_candidate["day_of_week"] and s["start_period"] == cascade_candidate["start_period"])
    )
    casc_dry = client.post(
        f"/api/v1/timetable/versions/{vid}/move",
        headers=hdrs,
        json={
            "session_id": cascade_candidate["id"],
            "day_of_week": target_occupied["day_of_week"],
            "start_period": target_occupied["start_period"],
            "allow_cascade": True,
            "dry_run": True,
        },
    )
    assert casc_dry.status_code == 200, casc_dry.text
    assert casc_dry.json()["validation"]["allowed"] is True
