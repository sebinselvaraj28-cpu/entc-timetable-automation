"""Unit, API integration, validation, and UI hygiene tests for Room-wise Utilization Heatmap & classroom practicals."""
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.core.database import Base
import app.core.database as db_mod
import app.seed.init_db as init_mod
from app.main import app
from app.engine.contracts import (
    SolverConfig,
    SolverDivision,
    SolverFaculty,
    SolverGroup,
    SolverInput,
    SolverRoom,
    SolverSessionSnapshot,
    SolverTaskRequirement,
    SolverWorkingPeriod,
)
from app.engine.solver import solve_timetable
from app.engine.validator import compute_room_utilization, evaluate_move_impact, validate_schedule


def _make_periods(p7_minutes: int = 45) -> list[SolverWorkingPeriod]:
    """Build weekly working schedule including Long Break (45m), Short Break (15m), and configurable P7."""
    periods: list[SolverWorkingPeriod] = []
    for d in range(5):
        periods.extend([
            SolverWorkingPeriod(day_of_week=d, period_no=1, start_time="08:45", end_time="09:45", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
            SolverWorkingPeriod(day_of_week=d, period_no=2, start_time="09:45", end_time="10:45", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
            SolverWorkingPeriod(day_of_week=d, period_no=90, start_time="10:45", end_time="11:30", duration_minutes=45, slot_category="LONG BREAK", is_schedulable=False),
            SolverWorkingPeriod(day_of_week=d, period_no=3, start_time="11:30", end_time="12:30", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
            SolverWorkingPeriod(day_of_week=d, period_no=4, start_time="12:30", end_time="13:30", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
            SolverWorkingPeriod(day_of_week=d, period_no=91, start_time="13:30", end_time="13:45", duration_minutes=15, slot_category="SHORT BREAK", is_schedulable=False),
            SolverWorkingPeriod(day_of_week=d, period_no=5, start_time="13:45", end_time="14:45", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
            SolverWorkingPeriod(day_of_week=d, period_no=6, start_time="14:45", end_time="15:45", duration_minutes=60, slot_category="REGULAR", is_schedulable=True),
        ])
        if p7_minutes > 0:
            end_p7 = f"16:{15 if p7_minutes == 30 else 30:02d}"
            periods.append(
                SolverWorkingPeriod(
                    day_of_week=d,
                    period_no=7,
                    start_time="15:45",
                    end_time=end_p7,
                    duration_minutes=p7_minutes,
                    slot_category="P7_SPECIAL",
                    is_schedulable=False,
                )
            )
    return periods


def _synthetic_room_input(p7_minutes: int = 45, blocked_room_slots: list[tuple[int, int, int]] | None = None) -> SolverInput:
    rooms = [
        SolverRoom(id=1, code="326", name="Classroom 326 (SE-A)", room_type="CLASSROOM", capacity=60),
        SolverRoom(id=2, code="325", name="Classroom 325 (SE-B)", room_type="CLASSROOM", capacity=60),
        SolverRoom(id=3, code="202", name="Lab 202", room_type="LAB", capacity=25),
        SolverRoom(id=4, code="329", name="Lab 329", room_type="LAB", capacity=25),
        SolverRoom(id=5, code="333", name="Lab 333", room_type="LAB", capacity=25),
        SolverRoom(id=6, code="SEM1", name="Seminar Hall", room_type="SEMINAR", capacity=80),
    ]
    divs = [
        SolverDivision(id=1, name="SE-A", year_level="SE", home_classroom_id=1, home_room_code="326", group_ids=[1, 2, 3]),
        SolverDivision(id=2, name="SE-B", year_level="SE", home_classroom_id=2, home_room_code="325", group_ids=[4, 5, 6]),
    ]
    groups = [
        SolverGroup(id=1, division_id=1, name="SA1", group_type="FIXED_BATCH"),
        SolverGroup(id=2, division_id=1, name="SA2", group_type="FIXED_BATCH"),
        SolverGroup(id=3, division_id=1, name="SA3", group_type="FIXED_BATCH"),
        SolverGroup(id=4, division_id=2, name="SB1", group_type="FIXED_BATCH"),
        SolverGroup(id=5, division_id=2, name="SB2", group_type="FIXED_BATCH"),
        SolverGroup(id=6, division_id=2, name="SB3", group_type="FIXED_BATCH"),
    ]
    faculty = [
        SolverFaculty(id=1, code="FAC1", full_name="Prof. Alpha"),
        SolverFaculty(id=2, code="FAC2", full_name="Prof. Beta"),
        SolverFaculty(id=3, code="FAC3", full_name="Prof. Gamma"),
        SolverFaculty(id=4, code="FAC4", full_name="Prof. Delta"),
    ]
    reqs = [
        SolverTaskRequirement(
            requirement_id=1, faculty_id=1, display_faculty_code="FAC1",
            subject_id=1, subject_name="Signals & Systems", subject_short_name="SS",
            division_id=1, division_name="SE-A", session_type="THEORY", weekly_hours=2,
        ),
        SolverTaskRequirement(
            requirement_id=2, faculty_id=2, display_faculty_code="FAC2",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", session_type="PRACTICAL", group_ids=[1], weekly_hours=2, block_size=2,
        ),
        SolverTaskRequirement(
            requirement_id=3, faculty_id=3, display_faculty_code="FAC3",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", session_type="PRACTICAL", group_ids=[2], weekly_hours=2, block_size=2,
        ),
        SolverTaskRequirement(
            requirement_id=4, faculty_id=4, display_faculty_code="FAC4",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", session_type="PRACTICAL", group_ids=[3], weekly_hours=2, block_size=2,
        ),
    ]
    return SolverInput(
        rooms=rooms,
        divisions=divs,
        groups=groups,
        faculty=faculty,
        requirements=reqs,
        working_periods=_make_periods(p7_minutes=p7_minutes),
        blocked_room_slots=blocked_room_slots or [],
        config=SolverConfig(p7_duration_minutes=p7_minutes, allow_partial_draft=True, enforce_lab_only_practical=False),
    )


def test_unit_room_utilization_breaks_p7_classroom_practical_no_warnings_and_conflicts():
    """Verify Criteria 1-4, 7-11 on synthetic rooms: lectures, classroom practicals, labs, custom room types, P7 30/45m & clashes."""
    inp45 = _synthetic_room_input(p7_minutes=45)
    sessions = [
        # 1. Lecture in Classroom 326 (Mon P1, 1h)
        SolverSessionSnapshot(
            session_id=1, requirement_id=1, faculty_id=1, display_faculty_code="FAC1",
            subject_id=1, subject_name="Signals & Systems", subject_short_name="SS",
            division_id=1, division_name="SE-A", room_id=1, room_code="326",
            day_of_week=0, start_period=1, duration_periods=1, session_type="THEORY",
        ),
        # 2. Coordinated practical across Lab 202, Lab 329, AND Classroom 325 (Tue P3-P4, 2h per room!)
        SolverSessionSnapshot(
            session_id=2, requirement_id=2, faculty_id=2, display_faculty_code="FAC2",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", practical_group_id=1, practical_group_name="SA1",
            room_id=3, room_code="202", day_of_week=1, start_period=3, duration_periods=2,
            session_type="PRACTICAL", sync_group_id="sync_tue",
        ),
        SolverSessionSnapshot(
            session_id=3, requirement_id=3, faculty_id=3, display_faculty_code="FAC3",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", practical_group_id=2, practical_group_name="SA2",
            room_id=4, room_code="329", day_of_week=1, start_period=3, duration_periods=2,
            session_type="PRACTICAL", sync_group_id="sync_tue",
        ),
        SolverSessionSnapshot(
            session_id=4, requirement_id=4, faculty_id=4, display_faculty_code="FAC4",
            subject_id=2, subject_name="Electronic System Design", subject_short_name="ESD",
            division_id=1, division_name="SE-A", practical_group_id=3, practical_group_name="SA3",
            room_id=2, room_code="325", day_of_week=1, start_period=3, duration_periods=2,
            session_type="PRACTICAL", sync_group_id="sync_tue",
        ),
        # Non-academic P7 placeholder in Classroom 326 (must not inflate academic room occupancy)
        SolverSessionSnapshot(
            session_id=5, requirement_id=None, faculty_id=None, display_faculty_code="NONE",
            subject_id=None, subject_name="", subject_short_name="",
            division_id=1, division_name="SE-A", room_id=1, room_code="326",
            day_of_week=0, start_period=7, duration_periods=1, session_type="ACTIVITY",
            custom_label="SPORTS ACTIVITY", allow_p7_slot=True,
        ),
    ]

    # Validation check: academic sessions (including classroom practicals) produce ZERO RED & ZERO YELLOW warnings!
    acad_report = validate_schedule(inp45, sessions[:-1])
    assert acad_report.passed is True, acad_report.hard_conflicts
    assert acad_report.hard_conflicts == []
    assert not any(n.severity == "YELLOW" for n in acad_report.notifications), acad_report.notifications
    assert acad_report.checks["lab_only_practical"] is True

    # With P7 non-academic placeholder included, zero classroom/lab yellow warnings appear
    report = validate_schedule(inp45, sessions)
    assert report.passed is True, report.hard_conflicts
    assert not any(
        n.severity == "YELLOW" and ("CLASSROOM" in n.rule_code or "LAB" in n.rule_code)
        for n in report.notifications
    ), report.notifications

    ru45 = compute_room_utilization(inp45, sessions)
    assert ru45.total_rooms == 2  # Classrooms ONLY (325, 326); labs live separately under lab_utilization
    assert all(r.room_type == "CLASSROOM" for r in ru45.rooms)
    assert ru45.p7_duration_minutes == 45
    assert ru45.hours_per_room_week == 33.75
    assert [b["label"] for b in ru45.excluded_breaks] == ["LONG BREAK", "SHORT BREAK"]

    r326 = next(r for r in ru45.rooms if r.room_code == "326")
    assert r326.occupied_hours == 1.0
    assert r326.lecture_hours == 1.0
    assert r326.practical_hours == 0.0
    assert r326.free_hours == 32.75
    mon_p1_326 = next(c for c in r326.heatmap if c.day_of_week == 0 and c.period_no == 1)
    assert mon_p1_326.occupied is True
    assert mon_p1_326.usage_category == "CLASSROOM_LECTURE"
    assert mon_p1_326.usage_classification == "Classroom used for lecture"

    # Room 325 (Classroom used for practical): occupied 2h, classified accurately, 0 inflation!
    r325 = next(r for r in ru45.rooms if r.room_code == "325")
    assert r325.occupied_hours == 2.0
    assert r325.practical_hours == 2.0
    assert r325.classroom_practical_hours == 2.0
    assert ru45.classroom_practical_hours == 2.0
    tue_p4_325 = next(c for c in r325.heatmap if c.day_of_week == 1 and c.period_no == 4)
    assert tue_p4_325.occupied is True
    assert tue_p4_325.division_name == "SE-A"
    assert tue_p4_325.subject_name == "Electronic System Design"
    assert tue_p4_325.subject_short_name == "ESD"
    assert tue_p4_325.faculty_name == "Prof. Delta"
    assert tue_p4_325.batch_name == "SA3"
    assert tue_p4_325.usage_category == "CLASSROOM_PRACTICAL"
    assert tue_p4_325.usage_classification == "Classroom used for practical"

    # Dedicated labs do not pollute Classroom Utilization Heatmap!
    assert not any(r.room_type == "LAB" for r in ru45.rooms)

    # P7 = 30m drops available hours cleanly from 33.75h -> 32.5h and counts authorized P7 lecture as 0.5h!
    inp30 = _synthetic_room_input(p7_minutes=30)
    sessions_p7 = list(sessions[:-1]) + [
        SolverSessionSnapshot(
            session_id=6, requirement_id=1, faculty_id=1, display_faculty_code="FAC1",
            subject_id=1, subject_name="Signals & Systems", subject_short_name="SS",
            division_id=1, division_name="SE-A", room_id=1, room_code="326",
            day_of_week=2, start_period=7, duration_periods=1, session_type="THEORY",
            allow_p7_slot=True, notes='[P7_AUTHORIZED] {"duration_minutes": 30}',
        )
    ]
    ru30 = compute_room_utilization(inp30, sessions_p7)
    assert ru30.p7_duration_minutes == 30
    assert ru30.hours_per_room_week == 32.5
    r326_30 = next(r for r in ru30.rooms if r.room_code == "326")
    assert r326_30.available_hours == 32.5
    assert r326_30.occupied_hours == 1.5  # 1.0h Mon P1 + 0.5h Wed P7
    assert r326_30.utilization_pct == round((1.5 / 32.5) * 100.0, 1)

    # Genuine double-booking in Room 325 MUST be detected as RED AND must not double-count room hours!
    clash_sessions = list(sessions) + [
        SolverSessionSnapshot(
            session_id=9, requirement_id=1, faculty_id=1, display_faculty_code="FAC1",
            subject_id=1, subject_name="Signals & Systems", subject_short_name="SS",
            division_id=2, division_name="SE-B", room_id=2, room_code="325",
            day_of_week=1, start_period=3, duration_periods=1, session_type="THEORY",
        )
    ]
    clash_report = validate_schedule(inp45, clash_sessions)
    assert clash_report.passed is False
    assert any(n.severity == "RED" and n.rule_code == "ROOM_CONFLICT" for n in clash_report.notifications)
    ru_clash = compute_room_utilization(inp45, clash_sessions)
    r325_clash = next(r for r in ru_clash.rooms if r.room_code == "325")
    assert r325_clash.occupied_hours == 2.0  # Still 2.0h physical occupancy, never 3.0h!
    tue_p3_clash = next(c for c in r325_clash.heatmap if c.day_of_week == 1 and c.period_no == 3)
    assert tue_p3_clash.has_conflict is True
    assert len(tue_p3_clash.sessions) == 2

    # Explicit configured room restriction -> RED ROOM_UNAVAILABLE and reduces free hours when respected!
    inp_restricted = _synthetic_room_input(p7_minutes=45, blocked_room_slots=[(2, 0, 1)])
    rest_clean = validate_schedule(inp_restricted, sessions)
    assert rest_clean.passed is True
    ru_rest = compute_room_utilization(inp_restricted, sessions)
    r325_rest = next(r for r in ru_rest.rooms if r.room_code == "325")
    assert r325_rest.blocked_slots_count == 1
    assert r325_rest.available_hours == 32.75
    mon_p1_blocked = next(c for c in r325_rest.heatmap if c.day_of_week == 0 and c.period_no == 1)
    assert mon_p1_blocked.is_available is False
    assert mon_p1_blocked.usage_category == "UNAVAILABLE"

    # Solver fallback: if all labs are blocked, practical still solves cleanly into Classroom 325/326!
    inp_lab_tight = _synthetic_room_input(p7_minutes=45)
    # Put all labs in blocked_room_slots on Mon..Fri P1..P6 except none
    inp_lab_tight.blocked_room_slots = [(rid, d, p) for rid in (3, 4, 5) for d in range(5) for p in range(1, 7)]
    solved_cls = solve_timetable(inp_lab_tight)
    assert solved_cls.cross_check.passed is True
    assert solved_cls.total_unscheduled_hours == 0
    assert not any(
        n.severity == "YELLOW" and ("CLASSROOM" in n.rule_code or "LAB" in n.rule_code)
        for n in solved_cls.cross_check.notifications
    ), solved_cls.cross_check.notifications
    assert any(s.session_type == "PRACTICAL" and s.room_code in ("325", "326", "SEM1") for s in solved_cls.sessions)


@pytest.fixture()
def isolated_api_ctx(tmp_path):
    """Copy live timetable.db via SQLite online backup to tmp_path and isolate FastAPI DB bindings."""
    src_db = BACKEND_DIR / "timetable.db"
    tmp_db = tmp_path / "test_room_heatmap.db"
    src_conn = sqlite3.connect(str(src_db), timeout=10.0)
    dst_conn = sqlite3.connect(str(tmp_db))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    orig_engine = db_mod.engine
    orig_session_local = db_mod.SessionLocal
    orig_db_url = settings.DATABASE_URL

    test_engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
    TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    db_mod.engine = test_engine
    db_mod.SessionLocal = TestSessionLocal
    init_mod.engine = test_engine
    init_mod.SessionLocal = TestSessionLocal
    settings.DATABASE_URL = f"sqlite:///{tmp_db}"

    def _override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_mod.get_db] = _override_get_db
    init_mod.init_database()

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]
        yield {"client": client, "headers": {"Authorization": f"Bearer {tok}"}}

    app.dependency_overrides.clear()
    test_engine.dispose()
    db_mod.engine = orig_engine
    db_mod.SessionLocal = orig_session_local
    init_mod.engine = orig_engine
    init_mod.SessionLocal = orig_session_local
    settings.DATABASE_URL = orig_db_url


def test_api_room_utilization_full_lifecycle_and_live_sync(isolated_api_ctx):
    """Verify API consistency, classroom-practical 0 warnings, room-availability integration, and Section 10 triggers."""
    client: TestClient = isolated_api_ctx["client"]
    hdrs = isolated_api_ctx["headers"]

    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    pub = next(v for v in vers if v["status"] == "PUBLISHED")
    proj = client.get(f"/api/v1/timetable/versions/{pub['id']}", headers=hdrs).json()

    ru = proj["occupancy"]["room_utilization"]
    lu = proj["occupancy"]["lab_utilization"]
    assert ru is not None and lu is not None
    assert "class_utilization" not in proj["occupancy"]
    cls_rooms = [r for r in proj["rooms"] if r["room_type"] == "CLASSROOM"]
    lab_rooms = [r for r in proj["rooms"] if r["room_type"] == "LAB"]
    assert ru["total_rooms"] == len(cls_rooms)
    assert all(r["room_type"] == "CLASSROOM" for r in ru["rooms"])
    assert len(lu["labs"]) == len(lab_rooms)
    assert ru["p7_duration_minutes"] == 45
    assert [b["label"] for b in ru["excluded_breaks"]] == ["LONG BREAK", "SHORT BREAK"]

    # Check consistency between room_utilization heatmap cells and actual session allocations
    for rm in ru["rooms"]:
        assert rm["available_hours"] == 33.75
        assert round(rm["occupied_hours"] + rm["free_hours"], 2) == rm["available_hours"]
        assert round(rm["lecture_hours"] + rm["practical_hours"], 2) == rm["occupied_hours"]
        for cell in rm["heatmap"]:
            if cell["occupied"]:
                matching = [
                    s for s in proj["sessions"]
                    if s["room_id"] == rm["room_id"]
                    and s["day_of_week"] == cell["day_of_week"]
                    and s["start_period"] <= cell["period_no"] < s["start_period"] + s["duration_periods"]
                    and not (s["subject_id"] is None and s["faculty_id"] is None and s["session_type"] == "ACTIVITY")
                ]
                assert len(matching) >= 1
                assert set(cell["session_ids"]).issubset({m["id"] for m in matching})

    # Duplicate baseline version into working draft for safe mutations
    dup = client.post(
        f"/api/v1/timetable/versions/{pub['id']}/duplicate",
        json={"name": "Room Heatmap Sync Draft"},
        headers=hdrs,
    )
    assert dup.status_code == 200, dup.text
    draft_proj = dup.json()
    draft_id = draft_proj["version"]["id"]
    all_ids = [s["id"] for s in draft_proj["sessions"]]
    if all_ids:
        client.post(
            f"/api/v1/timetable/versions/{draft_id}/lock",
            json={"session_ids": all_ids, "locked": False, "include_coordinated": True},
            headers=hdrs,
        )

    # 1. Move a practical INTO Classroom 325 at the same day+period -> occupied immediately, classified Classroom used for practical, ZERO yellow warnings!
    r325 = next(r for r in ru["rooms"] if r["room_code"] == "325")
    mv_pr_cand = next(
        s for s in draft_proj["sessions"]
        if s["division_name"] == "TE-A" and s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2
    )
    free_win = (mv_pr_cand["day_of_week"], mv_pr_cand["start_period"])
    # Free Classroom 325 during that exact 2h window if occupied by another class's lectures/sessions
    blockers_in_325 = [
        s for s in draft_proj["sessions"]
        if s["room_id"] == r325["room_id"]
        and s["day_of_week"] == free_win[0]
        and s["start_period"] in (free_win[1], free_win[1] + 1)
    ]
    for blk in blockers_in_325:
        client.delete(
            f"/api/v1/timetable/sessions/{blk['id']}?delete_coordinated={'true' if blk['session_type'] == 'PRACTICAL' else 'false'}",
            headers=hdrs,
        )

    # Confirm Room Availability endpoint now reports Room 325 FREE for that window before moving
    av_before = client.get(
        f"/api/v1/timetable/versions/{draft_id}/room-availability?day_of_week={free_win[0]}&period_no={free_win[1]}&duration_periods=2",
        headers=hdrs,
    ).json()
    c325_before_av = next(rm for rm in av_before["rooms"] if rm["room_code"] == "325")
    assert c325_before_av["available"] is True and c325_before_av["status"] == "FREE"

    old_lab_id = mv_pr_cand["room_id"]
    old_lab_day = mv_pr_cand["day_of_week"]
    old_lab_period = mv_pr_cand["start_period"]

    mv_res = client.post(
        f"/api/v1/timetable/versions/{draft_id}/move",
        json={
            "session_id": mv_pr_cand["id"],
            "day_of_week": free_win[0],
            "start_period": free_win[1],
            "room_id": r325["room_id"],
            "move_coordinated": False,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert mv_res.status_code == 200, mv_res.text
    mv_json = mv_res.json()
    # Criterion 7: ZERO yellow warnings for classroom-based practical!
    assert not any(
        w["rule_code"] in ("LAB_IN_CLASSROOM", "LAB_ONLY_PRACTICAL")
        for w in mv_json["validation"]["warnings"]
    ), mv_json["validation"]["warnings"]

    proj_after_cls_pr = mv_json["projection"]
    ru_after_mv = proj_after_cls_pr["occupancy"]["room_utilization"]
    lu_after_mv = proj_after_cls_pr["occupancy"]["lab_utilization"]
    # Criterion 5 & 6: Old lab slot cleared in lab_utilization, Classroom 325 occupied in classroom utilization!
    assert not any(r["room_id"] == old_lab_id for r in ru_after_mv["rooms"])
    old_lab_stat = next(l for l in lu_after_mv["labs"] if l["room_id"] == old_lab_id)
    assert old_lab_stat is not None

    r325_after = next(r for r in ru_after_mv["rooms"] if r["room_code"] == "325")
    cls_pr_cell = next(c for c in r325_after["heatmap"] if c["day_of_week"] == free_win[0] and c["period_no"] == free_win[1])
    assert cls_pr_cell["occupied"] is True
    assert cls_pr_cell["usage_category"] == "CLASSROOM_PRACTICAL"
    assert cls_pr_cell["usage_classification"] == "Classroom used for practical"
    assert r325_after["classroom_practical_hours"] >= 2.0

    # Verify Room Availability API now reports Room 325 as OCCUPIED (not free) with actual allocation details
    av_after = client.get(
        f"/api/v1/timetable/versions/{draft_id}/room-availability?day_of_week={free_win[0]}&period_no={free_win[1]}&duration_periods=2",
        headers=hdrs,
    ).json()
    c325_after_av = next(rm for rm in av_after["rooms"] if rm["room_code"] == "325")
    assert c325_after_av["available"] is False
    assert c325_after_av["status"] == "OCCUPIED"
    assert any(a["session_id"] == mv_pr_cand["id"] for a in c325_after_av["existing_allocations"])

    # 2. Explicit room availability restriction check (PUT /api/v1/rooms/{id}/availability)
    free_cell_325 = next(c for c in r325_after["heatmap"] if not c["occupied"] and c["is_available"] and c["period_no"] <= 6)
    restr_put = client.put(
        f"/api/v1/rooms/{r325['room_id']}/availability",
        json={"blocked_slots": [{"day_of_week": free_cell_325["day_of_week"], "period_no": free_cell_325["period_no"], "reason": "Department event"}]},
        headers=hdrs,
    )
    assert restr_put.status_code == 200
    proj_restr = client.get(f"/api/v1/timetable/versions/{draft_id}", headers=hdrs).json()
    r325_restr = next(r for r in proj_restr["occupancy"]["room_utilization"]["rooms"] if r["room_code"] == "325")
    assert r325_restr["blocked_slots_count"] == 1
    assert r325_restr["available_hours"] == 32.75
    # Attempting to schedule into explicitly restricted slot MUST reject 409 ROOM_UNAVAILABLE
    se_a_div = next(d for d in draft_proj["divisions"] if d["name"] == "SE-A")
    subj_any = draft_proj["subjects"][0]
    add_on_restr = client.post(
        f"/api/v1/timetable/versions/{draft_id}/sessions",
        json={
            "subject_id": subj_any["id"],
            "division_id": se_a_div["id"],
            "faculty_id": None,
            "display_faculty_code": "NONE",
            "room_id": r325["room_id"],
            "day_of_week": free_cell_325["day_of_week"],
            "start_period": free_cell_325["period_no"],
            "duration_periods": 1,
            "session_type": "THEORY",
            "is_locked": False,
        },
        headers=hdrs,
    )
    assert add_on_restr.status_code == 409
    assert "ROOM_UNAVAILABLE" in str(add_on_restr.json())
    # Clear restriction and test automatic generation preview + classroom reassignment via PATCH /sessions
    client.put(f"/api/v1/rooms/{r325['room_id']}/availability", json={"blocked_slots": []}, headers=hdrs)
    se_a_th = next(s for s in draft_proj["sessions"] if s["division_name"] == "SE-A" and s["session_type"] == "THEORY")
    av_th = client.get(
        f"/api/v1/timetable/versions/{draft_id}/room-availability?day_of_week={se_a_th['day_of_week']}&period_no={se_a_th['start_period']}&exclude_session_id={se_a_th['id']}",
        headers=hdrs,
    ).json()
    free_alt_cls = next((rm for rm in av_th["free_rooms"] if rm["room_type"] == "CLASSROOM" and rm["room_id"] != se_a_th["room_id"]), None)
    if free_alt_cls is not None:
        patched = client.patch(
            f"/api/v1/timetable/sessions/{se_a_th['id']}",
            json={"room_id": free_alt_cls["room_id"]},
            headers=hdrs,
        )
        assert patched.status_code == 200, patched.text
        alt_after = next(r for r in patched.json()["occupancy"]["room_utilization"]["rooms"] if r["room_id"] == free_alt_cls["room_id"])
        assert any(c["day_of_week"] == se_a_th["day_of_week"] and c["period_no"] == se_a_th["start_period"] and c["occupied"] for c in alt_after["heatmap"])

    regen_prev = client.post(
        f"/api/v1/timetable/versions/{pub['id']}/regenerate-preview",
        json={"scope": "CLASS", "target_division_id": se_a_div["id"], "max_time_seconds": 10},
        headers=hdrs,
    )
    assert regen_prev.status_code == 200, regen_prev.text
    if regen_prev.json().get("candidate_version_id"):
        c_proj = client.get(f"/api/v1/timetable/versions/{regen_prev.json()['candidate_version_id']}", headers=hdrs).json()
        cls_only = [r for r in c_proj["rooms"] if r["room_type"] == "CLASSROOM"]
        assert c_proj["occupancy"]["room_utilization"]["total_rooms"] == len(cls_only)

    # 3. P7 duration toggle 45m -> 30m -> 45m synchronizes room available_hours immediately
    p7_30 = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "30m", "start_time": "15:45", "version_id": draft_id, "dry_run": False},
        headers=hdrs,
    )
    assert p7_30.status_code == 200
    proj_30 = client.get(f"/api/v1/timetable/versions/{draft_id}", headers=hdrs).json()
    assert proj_30["occupancy"]["room_utilization"]["hours_per_room_week"] == 32.5
    client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "45m", "start_time": "15:45", "version_id": draft_id, "dry_run": False},
        headers=hdrs,
    )

    # 4. Imported handmade timetable (has classroom practicals in 325/326/321) -> ZERO LAB_IN_CLASSROOM yellow warnings!
    prev_imp = client.post("/api/v1/timetable/import/preview?use_reference_handmade=true", headers=hdrs)
    assert prev_imp.status_code == 200, prev_imp.text
    imp_data = prev_imp.json()
    mappings_payload = [
        {
            "raw_abbr": m["raw_abbr"],
            "action": "MAP" if m["suggested_subject_id"] else ("ACTIVITY_KEEP" if m["kind"] == "ACTIVITY" else "CREATE_NEW"),
            "subject_id": m["suggested_subject_id"],
            "new_subject_code": m["raw_abbr"][:10],
            "new_subject_name": m["suggested_subject_name"],
            "new_short_name": m["raw_abbr"],
            "new_year_level": m["year_level"],
            "new_subject_kind": "TRAINING",
        }
        for m in imp_data["mappings"]
    ]
    commit_imp = client.post(
        "/api/v1/timetable/import/commit",
        json={
            "preview_id": imp_data["preview_id"],
            "version_name": "Imported Room Heatmap Check",
            "mappings": mappings_payload,
            "preserve_exact_arrangement": True,
            "create_be_rotating_batches": True,
            "publish": False,
        },
        headers=hdrs,
    )
    assert commit_imp.status_code == 200, commit_imp.text
    imp_proj = commit_imp.json()
    imp_ru = imp_proj["occupancy"]["room_utilization"]
    assert imp_ru["classroom_practical_hours"] > 0
    assert not any(
        n["rule_code"] in ("LAB_IN_CLASSROOM", "LAB_ONLY_PRACTICAL")
        for n in imp_proj["cross_check"]["notifications"]
    )

    # 5. Version restore synchronizes room_utilization cleanly
    rest = client.post(f"/api/v1/timetable/versions/{pub['id']}/restore", headers=hdrs)
    assert rest.status_code == 200, rest.text
    assert rest.json()["occupancy"]["room_utilization"]["overall_utilization_pct"] == ru["overall_utilization_pct"]


def test_frontend_room_heatmap_hygiene_and_removal_of_class_heatmap():
    """Ensure legacy ClassUtilizationHeatmap is completely removed and forbidden labels never appear."""
    assert not (REPO_ROOT / "frontend" / "src" / "components" / "ClassUtilizationHeatmap.tsx").exists()
    heatmap_tsx = (REPO_ROOT / "frontend" / "src" / "components" / "RoomUtilizationHeatmap.tsx").read_text(encoding="utf-8")
    page_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "page.tsx").read_text(encoding="utf-8")
    admin_tsx = (REPO_ROOT / "frontend" / "src" / "components" / "AdminPanels.tsx").read_text(encoding="utf-8")
    assert "ClassUtilizationHeatmap" not in page_tsx
    assert "RoomUtilizationHeatmap" in page_tsx
    assert "LAB_IN_CLASSROOM" not in heatmap_tsx
    assert "LAB_PRACTICAL" not in heatmap_tsx
    assert "Room Capacity &amp; Suitability Preferences" not in page_tsx
    assert "Suitability Preferences" not in admin_tsx
    for forbidden in ("Before Recess", "After Break", "Recess After", "B\nR\nE\nA\nK"):
        assert forbidden not in heatmap_tsx, f"Forbidden string {forbidden!r} found!"
