"""Unit tests for hard scheduling constraints and validator logic on synthetic data."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.engine.contracts import (
    SolverConfig,
    SolverDivision,
    SolverFaculty,
    SolverFacultyCommitment,
    SolverGroup,
    SolverInput,
    SolverRoom,
    SolverRoomPreference,
    SolverSessionSnapshot,
    SolverTaskRequirement,
)
from app.engine.solver import solve_timetable


def _base_synthetic_input() -> SolverInput:
    rooms = [
        SolverRoom(id=1, code="326", room_type="CLASSROOM", capacity=60),
        SolverRoom(id=2, code="325", room_type="CLASSROOM", capacity=60),
        SolverRoom(id=3, code="202", room_type="LAB", capacity=25),
        SolverRoom(id=4, code="329", room_type="LAB", capacity=25),
        SolverRoom(id=5, code="334", room_type="LAB", capacity=25),
    ]
    divs = [
        SolverDivision(id=1, name="SE-A", home_classroom_id=1, group_ids=[1, 2, 3]),
        SolverDivision(id=2, name="SE-B", home_classroom_id=2, group_ids=[4, 5, 6]),
    ]
    groups = [
        SolverGroup(id=1, division_id=1, name="SA1", group_type="FIXED_BATCH", student_count=20),
        SolverGroup(id=2, division_id=1, name="SA2", group_type="FIXED_BATCH", student_count=20),
        SolverGroup(id=3, division_id=1, name="SA3", group_type="FIXED_BATCH", student_count=20),
        SolverGroup(id=4, division_id=2, name="SB1", group_type="FIXED_BATCH", student_count=20),
        SolverGroup(id=5, division_id=2, name="SB2", group_type="FIXED_BATCH", student_count=20),
        SolverGroup(id=6, division_id=2, name="SB3", group_type="FIXED_BATCH", student_count=20),
    ]
    faculty = [
        SolverFaculty(id=1, code="VMJ", full_name="Dr. V. M. Joshi"),
        SolverFaculty(id=2, code="PG", full_name="Mrs. Pradhnya Gajgate"),
        SolverFaculty(id=3, code="CHJ", full_name="Mrs. C. H. Jain"),
    ]
    prefs = [
        SolverRoomPreference(subject_id=1, room_id=3, priority_rank=1, is_required=True),
        SolverRoomPreference(subject_id=2, room_id=4, priority_rank=1, is_required=True),
        SolverRoomPreference(subject_id=2, room_id=5, priority_rank=2, is_required=False),
    ]
    reqs = [
        SolverTaskRequirement(
            requirement_id=1,
            faculty_id=1,
            secondary_faculty_id=2,
            display_faculty_code="VMJ / PG",
            attribution_status="PENDING_VERIFICATION",
            subject_id=2,
            subject_name="Marathi",
            subject_short_name="MAR",
            division_id=1,
            division_name="SE-A",
            session_type="THEORY",
            weekly_hours=1,
            block_size=1,
            priority_tier=1,
            is_provisional=True,
        ),
        SolverTaskRequirement(
            requirement_id=2,
            faculty_id=2,
            display_faculty_code="PG",
            subject_id=2,
            subject_name="Marathi",
            subject_short_name="MAR",
            division_id=1,
            division_name="SE-A",
            session_type="PRACTICAL",
            group_ids=[1, 2],
            weekly_hours=2,
            block_size=2,
            priority_tier=1,
        ),
        SolverTaskRequirement(
            requirement_id=3,
            faculty_id=3,
            display_faculty_code="CHJ",
            subject_id=3,
            subject_name="Project Management",
            subject_short_name="PM",
            division_id=1,
            division_name="SE-A",
            session_type="THEORY",
            weekly_hours=3,
            block_size=1,
            priority_tier=2,
            syllabus_hours=2,
        ),
        SolverTaskRequirement(
            requirement_id=4,
            faculty_id=3,
            display_faculty_code="CHJ",
            subject_id=3,
            subject_name="Project Management",
            subject_short_name="PM",
            division_id=2,
            division_name="SE-B",
            session_type="THEORY",
            weekly_hours=3,
            block_size=1,
            priority_tier=2,
            syllabus_hours=2,
        ),
    ]
    return SolverInput(
        rooms=rooms,
        divisions=divs,
        groups=groups,
        faculty=faculty,
        room_preferences=prefs,
        requirements=reqs,
    )


def test_vmj_pg_dual_blocking_and_se_shared_separation():
    inp = _base_synthetic_input()
    out = solve_timetable(inp)
    assert out.cross_check.passed, out.cross_check.hard_conflicts
    assert out.total_unscheduled_hours == 0

    # Check VMJ / PG single session blocks PG from teaching SA1/SA2 in same slot
    mar_th = [s for s in out.sessions if s.requirement_id == 1]
    assert len(mar_th) == 1
    assert mar_th[0].display_faculty_code == "VMJ / PG"
    pg_pr = [s for s in out.sessions if s.requirement_id == 2]
    assert len(pg_pr) == 2
    for pr in pg_pr:
        assert not (
            pr.day_of_week == mar_th[0].day_of_week
            and mar_th[0].start_period in (pr.start_period, pr.start_period + 1)
        )

    # Check CHJ Project Management sessions for SE-A and SE-B never overlap
    pm_a = {(s.day_of_week, s.start_period) for s in out.sessions if s.requirement_id == 3}
    pm_b = {(s.day_of_week, s.start_period) for s in out.sessions if s.requirement_id == 4}
    assert len(pm_a & pm_b) == 0


def test_faculty_commitment_and_locked_session_preservation():
    inp = _base_synthetic_input()
    # Block CHJ on all of Day 0
    inp.faculty[2].commitments.append(
        SolverFacultyCommitment(faculty_id=3, commitment_type="UNAVAILABLE_DAY", day_of_week=0)
    )
    # Lock SE-A PM on Day 2 P3 Room 326
    inp.locked_sessions.append(
        SolverSessionSnapshot(
            session_id=99,
            requirement_id=3,
            faculty_id=3,
            display_faculty_code="CHJ",
            subject_id=3,
            subject_name="Project Management",
            subject_short_name="PM",
            division_id=1,
            division_name="SE-A",
            room_id=1,
            room_code="326",
            day_of_week=2,
            start_period=3,
            duration_periods=1,
            session_type="THEORY",
            is_locked=True,
        )
    )
    out = solve_timetable(inp)
    assert out.cross_check.passed
    chj_sessions = [s for s in out.sessions if s.faculty_id == 3]
    assert all(s.day_of_week != 0 for s in chj_sessions)
    assert any(s.requirement_id == 3 and s.day_of_week == 2 and s.start_period == 3 and s.is_locked for s in chj_sessions)


def test_theory_never_uses_lab_and_p7_never_used():
    inp = _base_synthetic_input()
    # Remove classrooms for SE-A PM so theory cannot cheat into a LAB
    inp.rooms = [r for r in inp.rooms if r.room_type == "LAB"]
    out = solve_timetable(inp)
    assert out.cross_check.checks["p7_untouched"]
    assert out.cross_check.checks["classroom_only_theory"]
    assert all(s.session_type == "PRACTICAL" for s in out.sessions)
    assert all(1 <= s.start_period <= 6 for s in out.sessions)


def test_minimal_perturbation_when_increasing_hours():
    inp = _base_synthetic_input()
    baseline = solve_timetable(inp)
    assert baseline.cross_check.passed

    inp2 = _base_synthetic_input()
    inp2.baseline_sessions = baseline.sessions
    # Increase SE-A PM from 3 to 4 hours
    inp2.requirements[2].weekly_hours = 4
    inp2.config = SolverConfig(perturbation_penalty=500)
    updated = solve_timetable(inp2)
    assert updated.cross_check.passed
    assert updated.total_scheduled_hours == baseline.total_scheduled_hours + 1
    # Existing Marathi sessions remain unchanged
    mar_base = {(s.requirement_id, s.practical_group_id, s.day_of_week, s.start_period) for s in baseline.sessions if s.subject_id == 2}
    mar_upd = {(s.requirement_id, s.practical_group_id, s.day_of_week, s.start_period) for s in updated.sessions if s.subject_id == 2}
    assert mar_base == mar_upd
