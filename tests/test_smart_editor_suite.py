"""Comprehensive 15-scenario automated suite for the Interactive Smart Timetable Editor & Engine."""
from __future__ import annotations

import copy
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def _preserve_db_around_smart_editor():
    db_path = Path(__file__).resolve().parents[1] / "backend" / "timetable.db"
    bak_path = Path(__file__).resolve().parents[1] / "backend" / "backups" / "_pytest_smart_restore_tmp.db"
    shutil.copy2(db_path, bak_path)
    yield
    app.dependency_overrides.clear()
    engine.dispose()
    if bak_path.exists():
        shutil.copy2(bak_path, db_path)
        bak_path.unlink(missing_ok=True)
from app.models.academic import AcademicTerm, FacultyAbsence
from app.models.schedule import (
    FacultySubstitution,
    ScheduleCommandHistory,
    ScheduleVersion,
    ScheduledSession,
    UnscheduledRequirement,
)
from app.models.system import AuditLog
from app.seed.term2_seed import seed_term2_data
from app.services.scheduler_bridge import generate_and_persist_schedule


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _ensure_baseline_version_id() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_term2_data(db)
        term = db.query(AcademicTerm).filter(AcademicTerm.name == "2026-27 Term-II").one()
        ver = (
            db.query(ScheduleVersion)
            .filter(
                ScheduleVersion.term_id == term.id,
                ScheduleVersion.version_type == "STANDARD",
                ScheduleVersion.is_approved.is_(True),
            )
            .order_by(ScheduleVersion.version_number.desc())
            .first()
        )
        if not ver:
            ver = (
                db.query(ScheduleVersion)
                .filter(ScheduleVersion.term_id == term.id, ScheduleVersion.status == "PUBLISHED")
                .order_by(ScheduleVersion.version_number.desc())
                .first()
            )
        if not ver:
            ver, _ = generate_and_persist_schedule(
                db=db, term_id=term.id, name="Term-II Baseline", created_by="pytest", publish=True
            )
        return ver.id
    finally:
        db.close()


def _clone_draft_version(base_version_id: int, label: str = "Test Sandbox") -> int:
    db = SessionLocal()
    try:
        base = db.query(ScheduleVersion).filter(ScheduleVersion.id == base_version_id).one()
        max_no = (
            db.query(ScheduleVersion.version_number)
            .filter(ScheduleVersion.term_id == base.term_id)
            .order_by(ScheduleVersion.version_number.desc())
            .first()
        )
        next_no = (max_no[0] + 1) if max_no else 1
        clone = ScheduleVersion(
            term_id=base.term_id,
            version_number=next_no,
            name=f"{label} #{next_no}",
            status="DRAFT",
            solver_status=base.solver_status,
            solve_time_ms=base.solve_time_ms,
            total_required_hours=base.total_required_hours,
            total_scheduled_hours=base.total_scheduled_hours,
            total_unscheduled_hours=base.total_unscheduled_hours,
            hard_conflicts_count=base.hard_conflicts_count,
            created_by="pytest",
        )
        db.add(clone)
        db.flush()

        for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == base.id).all():
            db.add(
                ScheduledSession(
                    version_id=clone.id,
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
                    is_locked=False,  # Start clean per scenario
                    is_provisional=s.is_provisional,
                    attribution_status=s.attribution_status,
                    sync_group_id=s.sync_group_id,
                    split_group_id=s.split_group_id,
                    split_part_index=s.split_part_index,
                    notes=s.notes,
                )
            )
        for u in db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id == base.id).all():
            db.add(
                UnscheduledRequirement(
                    version_id=clone.id,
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
        db.commit()
        return clone.id
    finally:
        db.close()


def _cleanup_versions(version_ids: list[int], absence_ids: list[int] | None = None) -> None:
    db = SessionLocal()
    try:
        if absence_ids:
            db.query(FacultySubstitution).filter(FacultySubstitution.absence_id.in_(absence_ids)).delete(synchronize_session=False)
            db.query(FacultyAbsence).filter(FacultyAbsence.id.in_(absence_ids)).delete(synchronize_session=False)
        for vid in version_ids:
            db.query(FacultySubstitution).filter(FacultySubstitution.version_id == vid).delete(synchronize_session=False)
            db.query(ScheduleCommandHistory).filter(ScheduleCommandHistory.version_id == vid).delete(synchronize_session=False)
            db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id == vid).delete(synchronize_session=False)
            db.query(ScheduledSession).filter(ScheduledSession.version_id == vid).delete(synchronize_session=False)
            db.query(AuditLog).filter(AuditLog.entity_type == "ScheduleVersion", AuditLog.entity_id == str(vid)).delete(synchronize_session=False)
            db.query(ScheduleVersion).filter(ScheduleVersion.id == vid).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module")
def baseline_id() -> int:
    return _ensure_baseline_version_id()


def _find_valid_lecture_move(client: TestClient, hdrs: dict, vid: int, division_name: str, require_empty_target: bool = True):
    proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
    sessions = proj["sessions"]
    # Try moving a P5 or P6 lecture first so Rule 2 lecture-only mornings aren't impacted
    candidates = [
        s for s in sessions
        if s["division_name"] == division_name and s["session_type"] == "THEORY" and s["start_period"] >= 3
    ] or [s for s in sessions if s["division_name"] == division_name and s["session_type"] == "THEORY"]

    for sess in candidates:
        for d in range(5):
            for p in range(1, 7):
                if d == sess["day_of_week"] and p == sess["start_period"]:
                    continue
                if require_empty_target:
                    occupied = any(
                        x["division_name"] == division_name and x["day_of_week"] == d and x["start_period"] <= p < x["start_period"] + x["duration_periods"]
                        for x in sessions
                    )
                    if occupied:
                        continue
                dry = client.post(
                    f"/api/v1/timetable/versions/{vid}/move",
                    json={"session_id": sess["id"], "day_of_week": d, "start_period": p, "dry_run": True},
                    headers=hdrs,
                ).json()
                if dry["validation"]["allowed"]:
                    return sess, d, p, dry["validation"]
    return None, None, None, None


def test_1_move_lecture_leaves_unrelated_classes_unchanged(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test1")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj_before = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()

            # Delete 1 TE-A afternoon lecture to free a slot (since TE-A is 30/30 full), then move another TE-A lecture into it
            te_a_p6 = next(
                s for s in proj_before["sessions"]
                if s["division_name"] == "TE-A" and s["session_type"] == "THEORY" and s["start_period"] >= 5
            )
            r_del = client.delete(f"/api/v1/timetable/sessions/{te_a_p6['id']}", headers=hdrs)
            assert r_del.status_code == 200

            mid_proj = r_del.json()
            sess, target_d, target_p, _ = _find_valid_lecture_move(client, hdrs, vid, "TE-A")
            assert sess is not None, "Expected a valid TE-A lecture move into freed slot"

            unrelated_before = sorted(
                (s["id"], s["division_name"], s["day_of_week"], s["start_period"], s["room_id"], s["faculty_id"])
                for s in mid_proj["sessions"]
                if s["division_name"] != "TE-A"
            )

            r_move = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sess["id"], "day_of_week": target_d, "start_period": target_p, "dry_run": False},
                headers=hdrs,
            )
            assert r_move.status_code == 200, r_move.text
            proj_after = r_move.json()["projection"]

            moved = next(s for s in proj_after["sessions"] if s["id"] == sess["id"])
            assert moved["day_of_week"] == target_d
            assert moved["start_period"] == target_p

            unrelated_after = sorted(
                (s["id"], s["division_name"], s["day_of_week"], s["start_period"], s["room_id"], s["faculty_id"])
                for s in proj_after["sessions"]
                if s["division_name"] != "TE-A"
            )
            assert unrelated_before == unrelated_after
    finally:
        _cleanup_versions([vid])


def test_2_coordinated_practical_move_syncs_all_batches(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test2")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()

            # Find a 3-batch practical window in TE-A or BE and free destination 2h window if needed
            # BE only uses 21/30 slots so find a BE or TE-A coordinated practical and swap out target day
            # Better: remove 2 sessions in a clean BE 2h window or pick BE practical block if BE has >=2 parallel groups!
            te_a_pracs = [s for s in proj["sessions"] if s["division_name"] == "TE-A" and s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2]
            sample_pr = te_a_pracs[0]
            orig_day = sample_pr["day_of_week"]
            orig_start = sample_pr["start_period"]
            siblings_orig = [
                s for s in te_a_pracs if s["day_of_week"] == orig_day and s["start_period"] == orig_start
            ]
            assert len(siblings_orig) == 3
            orig_rooms = {s["id"]: s["room_id"] for s in siblings_orig}

            # Move to an empty 2h window in TE-A by clearing two P5-P6 lectures on a day with <2 PR slots
            w_summary = next(w for w in proj["weekly_summary"] if w["division_name"] == "TE-A")
            day_names = ["MON", "TUE", "WED", "THU", "FRI"]
            dest_day = next(
                d for d in range(5)
                if d != orig_day and w_summary["daily_practical_slots"][day_names[d]] < 2
            )
            deleted_ids = set()
            for p_clear in (5, 6):
                occ = [
                    s for s in proj["sessions"]
                    if s["division_name"] == "TE-A" and s["day_of_week"] == dest_day and s["start_period"] <= p_clear < s["start_period"] + s["duration_periods"]
                ]
                for o in occ:
                    if o["id"] in deleted_ids:
                        continue
                    assert client.delete(f"/api/v1/timetable/sessions/{o['id']}", headers=hdrs).status_code == 200
                    deleted_ids.add(o["id"])

            # Also free destination faculties if any clashes exist
            r_dry = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sample_pr["id"], "day_of_week": dest_day, "start_period": 5, "move_coordinated": True, "dry_run": True},
                headers=hdrs,
            )
            if not r_dry.json()["validation"]["allowed"]:
                # Test coordinated move in BE or check conflict-free day/period
                # Delete one other TE-A conflicting faculty/lab session on dest_day P5-P6 to make an exact clean lab slot
                cur = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()["sessions"]
                sib_facs = {s["faculty_id"] for s in siblings_orig}
                sib_rooms = {s["room_id"] for s in siblings_orig}
                for o in cur:
                    if o["day_of_week"] == dest_day and o["start_period"] in (5, 6) and (
                        o["faculty_id"] in sib_facs or o["room_id"] in sib_rooms
                    ):
                        client.delete(f"/api/v1/timetable/sessions/{o['id']}", headers=hdrs)

            r_move = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sample_pr["id"], "day_of_week": dest_day, "start_period": 5, "move_coordinated": True, "dry_run": False},
                headers=hdrs,
            )
            assert r_move.status_code == 200, r_move.text
            data = r_move.json()
            assert data["coordinated_count"] == 3
            after_by_id = {s["id"]: s for s in data["projection"]["sessions"]}
            for sid, old_room in orig_rooms.items():
                assert after_by_id[sid]["day_of_week"] == dest_day
                assert after_by_id[sid]["start_period"] == 5
                assert after_by_id[sid]["room_id"] == old_room
    finally:
        _cleanup_versions([vid])


def test_3_and_15_split_practical_and_across_break_then_merge(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test3_15")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()

            # Test 15 & Test 3 using BE practical block on afternoon P3-P4 split cleanly to across-break P4 + P5 (same day!)
            # First ensure BE has an empty slot at P5 on that practical's day (BE only uses 21/30 slots)
            be_pracs = [s for s in proj["sessions"] if s["division_name"] == "BE" and s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2]
            if not be_pracs:
                be_pracs = [s for s in proj["sessions"] if s["division_name"] == "SE-A" and s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2]
            target_pr = be_pracs[0]
            div_name = target_pr["division_name"]
            total_req_hours_before = sum(r["scheduled_hours"] for r in proj["subject_hours_report"] if r["division_name"] == div_name)
            same_day_slot = target_pr["day_of_week"]

            # Vacate P3, P4, P5, P6 on same_day_slot for that division & clear same-faculty/lab in P4+P5 across break
            cur_sessions = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()["sessions"]
            siblings = [
                s for s in cur_sessions
                if s["division_id"] == target_pr["division_id"] and s["day_of_week"] == same_day_slot and s["start_period"] == target_pr["start_period"]
            ]
            sib_facs = {s["faculty_id"] for s in siblings}
            sib_rooms = {s["room_id"] for s in siblings}
            sib_ids = {s["id"] for s in siblings}
            for s in cur_sessions:
                if s["id"] in sib_ids:
                    continue
                sess_periods = range(s["start_period"], s["start_period"] + s["duration_periods"])
                if s["day_of_week"] == same_day_slot and any(p in (4, 5) for p in sess_periods):
                    if s["division_id"] == target_pr["division_id"] or s["faculty_id"] in sib_facs or s["room_id"] in sib_rooms:
                        client.delete(f"/api/v1/timetable/sessions/{s['id']}", headers=hdrs)

            # Update total hours right before split so deletion delta doesn't skew Test 3 check
            pre_split_proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            div_sched_before_split = sum(
                s["duration_periods"] for s in pre_split_proj["sessions"] if s["division_id"] == target_pr["division_id"]
            )

            # Perform across-break split: Part 1 at P4 (before midday break), Part 2 at P5 (after midday break)
            r_split = client.post(
                f"/api/v1/timetable/versions/{vid}/split-practical",
                json={
                    "session_id": target_pr["id"],
                    "part1_day": same_day_slot,
                    "part1_period": 4,
                    "part2_day": same_day_slot,
                    "part2_period": 5,
                    "split_coordinated": True,
                    "dry_run": False,
                },
                headers=hdrs,
            )
            assert r_split.status_code == 200, r_split.text
            split_data = r_split.json()
            assert split_data["validation"]["allowed"] is True
            after_split_proj = split_data["projection"]
            assert after_split_proj["cross_check"]["passed"] is True, after_split_proj["cross_check"]["hard_conflicts"]

            split_parts = [
                s for s in after_split_proj["sessions"] if s["split_group_id"] is not None and s["division_id"] == target_pr["division_id"]
            ]
            assert len(split_parts) == len(siblings) * 2
            assert all(s["duration_periods"] == 1 for s in split_parts)
            assert sorted({s["start_period"] for s in split_parts}) == [4, 5]

            # Exact total scheduled hours preserved (zero extra hours added!)
            div_sched_after_split = sum(
                s["duration_periods"] for s in after_split_proj["sessions"] if s["division_id"] == target_pr["division_id"]
            )
            assert div_sched_after_split == div_sched_before_split

            # Now free P3 if needed and Merge Back into continuous 2h lab at P3-P4
            for s in after_split_proj["sessions"]:
                if s["split_group_id"] is not None:
                    continue
                sess_periods = range(s["start_period"], s["start_period"] + s["duration_periods"])
                if s["day_of_week"] == same_day_slot and any(p in (3, 4) for p in sess_periods):
                    if s["division_id"] == target_pr["division_id"] or s["faculty_id"] in sib_facs or s["room_id"] in sib_rooms:
                        client.delete(f"/api/v1/timetable/sessions/{s['id']}", headers=hdrs)

            r_merge = client.post(
                f"/api/v1/timetable/versions/{vid}/merge-practical",
                json={
                    "split_group_id": split_parts[0]["split_group_id"],
                    "target_day": same_day_slot,
                    "target_start_period": 3,
                    "merge_coordinated": True,
                    "dry_run": False,
                },
                headers=hdrs,
            )
            assert r_merge.status_code == 200, r_merge.text
            merged_proj = r_merge.json()["projection"]
            assert not any(
                s["split_group_id"] == split_parts[0]["split_group_id"] for s in merged_proj["sessions"]
            )
            merged_blocks = [
                s for s in merged_proj["sessions"]
                if s["division_id"] == target_pr["division_id"] and s["day_of_week"] == same_day_slot and s["start_period"] == 3 and s["duration_periods"] == 2
            ]
            assert len(merged_blocks) == len(siblings)
            assert total_req_hours_before > 0
    finally:
        _cleanup_versions([vid])


def test_4_locked_block_protection(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test4")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            sess, target_d, target_p, _ = _find_valid_lecture_move(client, hdrs, vid, "BE")
            if sess is None:
                proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
                sess = next(s for s in proj["sessions"] if s["division_name"] == "BE")
                target_d, target_p = (sess["day_of_week"] + 1) % 5, sess["start_period"]

            r_lock = client.post(
                f"/api/v1/timetable/versions/{vid}/lock",
                json={"session_ids": [sess["id"]], "locked": True},
                headers=hdrs,
            )
            assert r_lock.status_code == 200

            # Attempt /move on locked block -> 409
            r_move = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sess["id"], "day_of_week": target_d, "start_period": target_p, "dry_run": False},
                headers=hdrs,
            )
            assert r_move.status_code == 409

            # Attempt PATCH /sessions/{id} on locked block -> 409
            r_patch = client.patch(
                f"/api/v1/timetable/sessions/{sess['id']}",
                json={"day_of_week": target_d, "start_period": target_p},
                headers=hdrs,
            )
            assert r_patch.status_code == 409

            # Verify slot unchanged
            after_proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            cur = next(s for s in after_proj["sessions"] if s["id"] == sess["id"])
            assert (cur["day_of_week"], cur["start_period"]) == (sess["day_of_week"], sess["start_period"])
    finally:
        _cleanup_versions([vid])


def test_5_max_2_practical_slots_per_day_enforced(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test5")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            # Find a division & day that already has 2 practical slots (SE-A or TE-A)
            target_div = None
            full_pr_day = None
            for w in proj["weekly_summary"]:
                for d_idx, dn in enumerate(["MON", "TUE", "WED", "THU", "FRI"]):
                    if w["daily_practical_slots"].get(dn, 0) >= 2:
                        target_div = w["division_name"]
                        full_pr_day = d_idx
                        break
                if full_pr_day is not None:
                    break
            assert target_div is not None

            # Pick a practical in that division from a DIFFERENT day and try moving onto full_pr_day in an unused period
            other_pr = next(
                s for s in proj["sessions"]
                if s["division_name"] == target_div and s["session_type"] == "PRACTICAL" and s["day_of_week"] != full_pr_day
            )
            busy_pr_periods = {
                s["start_period"]
                for s in proj["sessions"]
                if s["division_name"] == target_div and s["day_of_week"] == full_pr_day and s["session_type"] == "PRACTICAL"
            }
            free_win = next(p for p in (1, 3, 5) if p not in busy_pr_periods)
            r_bad = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": other_pr["id"], "day_of_week": full_pr_day, "start_period": free_win, "dry_run": False},
                headers=hdrs,
            )
            assert r_bad.status_code == 409
            assert any(
                "MAX_2_PRACTICAL_SLOTS" in e["rule_code"] or "Maximum permitted" in e["explanation"]
                for e in r_bad.json()["detail"]["validation"]["hard_errors"]
            )
    finally:
        _cleanup_versions([vid])


def test_6_protected_lecture_only_morning_enforced(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test6")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            # Pick a division with exactly 3 lecture-only mornings and 2 morning practical days
            target_w = next(w for w in proj["weekly_summary"] if w["lecture_only_mornings"] == 3)
            lec_day_name = target_w["lecture_morning_day_names"][0]
            lec_day_idx = ["MON", "TUE", "WED", "THU", "FRI"].index(lec_day_name)

            # Take an afternoon practical from another day and attempt moving to P1-P2 of that lecture-only morning
            afternoon_pr = next(
                (
                    s for s in proj["sessions"]
                    if s["division_name"] == target_w["division_name"] and s["session_type"] == "PRACTICAL" and s["start_period"] >= 3 and s["day_of_week"] != lec_day_idx
                ),
                next(s for s in proj["sessions"] if s["division_name"] == target_w["division_name"] and s["session_type"] == "PRACTICAL"),
            )
            r_bad = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": afternoon_pr["id"], "day_of_week": lec_day_idx, "start_period": 1, "dry_run": False},
                headers=hdrs,
            )
            assert r_bad.status_code == 409
            err_codes = {e["rule_code"] for e in r_bad.json()["detail"]["validation"]["hard_errors"]}
            assert bool(err_codes & {"LECTURE_ONLY_MORNING_VIOLATED", "MORNING_PRAC_LIMIT", "DIVISION_PRACTICAL_CLASH"})
    finally:
        _cleanup_versions([vid])


def test_7_faculty_conflict_prevention(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test7")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            # Find a faculty F who teaches multiple sessions across divisions, move one BE session of F onto another session's (day, period) where F is already busy!
            be_lecs = [s for s in proj["sessions"] if s["division_name"] == "BE" and s["session_type"] == "THEORY" and s["faculty_id"]]
            clash_target = None
            moving_sess = None
            for s_be in be_lecs:
                for other in proj["sessions"]:
                    if other["id"] != s_be["id"] and other["division_id"] != s_be["division_id"] and other["faculty_id"] == s_be["faculty_id"]:
                        # Check if BE slot at other's (day, period) is otherwise free in BE so faculty conflict is explicitly tested
                        be_busy = any(
                            x["division_id"] == s_be["division_id"] and x["day_of_week"] == other["day_of_week"] and x["start_period"] <= other["start_period"] < x["start_period"] + x["duration_periods"]
                            for x in proj["sessions"]
                        )
                        if not be_busy:
                            moving_sess = s_be
                            clash_target = other
                            break
                if clash_target:
                    break

            if not clash_target:
                moving_sess = be_lecs[0]
                clash_target = next(
                    o for o in proj["sessions"]
                    if o["id"] != moving_sess["id"] and o["faculty_id"] == moving_sess["faculty_id"]
                )

            r_bad = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": moving_sess["id"], "day_of_week": clash_target["day_of_week"], "start_period": clash_target["start_period"], "dry_run": False},
                headers=hdrs,
            )
            assert r_bad.status_code == 409
            assert any(
                "FACULTY_CONFLICT" in e["rule_code"] or "already teaching" in e["explanation"].lower()
                for e in r_bad.json()["detail"]["validation"]["hard_errors"]
            )
    finally:
        _cleanup_versions([vid])


def test_8_laboratory_conflict_prevention(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test8")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            pracs = [s for s in proj["sessions"] if s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2]
            pr1 = pracs[0]
            # Pick a lab occupied at pr1's (day, start_period) by ANOTHER batch!
            occupied_same_slot = next(
                s for s in pracs
                if s["day_of_week"] == pr1["day_of_week"] and s["start_period"] == pr1["start_period"] and s["room_id"] != pr1["room_id"]
            )
            r_bad = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={
                    "session_id": pr1["id"],
                    "room_id": occupied_same_slot["room_id"],
                    "move_coordinated": False,
                    "dry_run": False,
                },
                headers=hdrs,
            )
            assert r_bad.status_code == 409
            assert any(
                e["rule_code"] in ("LAB_CONFLICT", "ROOM_CONFLICT") or "simultaneously" in e["explanation"].lower()
                for e in r_bad.json()["detail"]["validation"]["hard_errors"]
            )
    finally:
        _cleanup_versions([vid])


def test_9_faculty_absence_suggestions_and_atomic_substitution(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test9")
    created_absences: list[int] = []
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            # Pick an unlocked session's faculty on a specific day
            sample_sess = next(s for s in proj["sessions"] if s["session_type"] == "THEORY" and s["faculty_id"])
            fid = sample_sess["faculty_id"]
            day_idx = sample_sess["day_of_week"]

            r_abs = client.post(
                "/api/v1/faculty/absences",
                json={"faculty_id": fid, "absence_type": "ABSENT_DAY", "day_of_week": day_idx, "reason": "Conference"},
                headers=hdrs,
            )
            assert r_abs.status_code == 200, r_abs.text
            abs_id = r_abs.json()["id"]
            created_absences.append(abs_id)

            r_sug = client.get(f"/api/v1/faculty/absences/{abs_id}/suggestions?version_id={vid}", headers=hdrs)
            assert r_sug.status_code == 200, r_sug.text
            affected = r_sug.json()["affected_sessions"]
            assert len(affected) >= 1
            assert any(a["session_id"] == sample_sess["id"] for a in affected)

            first_aff = next(a for a in affected if a["session_id"] == sample_sess["id"])
            assert len(first_aff["candidates"]) > 0
            repl = first_aff["candidates"][0]

            r_apply = client.post(
                f"/api/v1/faculty/substitutions/apply?version_id={vid}",
                json={
                    "absence_id": abs_id,
                    "assignments": [{"session_id": sample_sess["id"], "replacement_faculty_id": repl["faculty_id"]}],
                    "notes": "Test9 substitution",
                },
                headers=hdrs,
            )
            assert r_apply.status_code == 200, r_apply.text

            after_proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            updated_sess = next(s for s in after_proj["sessions"] if s["id"] == sample_sess["id"])
            assert updated_sess["faculty_id"] == repl["faculty_id"]

            r_mgmt = client.get(f"/api/v1/faculty/management?version_id={vid}", headers=hdrs)
            assert r_mgmt.status_code == 200
            assert len(r_mgmt.json()["substitutions"]) >= 1
    finally:
        _cleanup_versions([vid], created_absences)


def test_10_scoped_regeneration_preserves_locks_and_other_classes(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test10")
    created_candidates: list[int] = []
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            be_div = next(d for d in proj["divisions"] if d["name"] == "BE")
            be_sessions = [s for s in proj["sessions"] if s["division_id"] == be_div["id"]]
            lock_target = be_sessions[0]

            client.post(
                f"/api/v1/timetable/versions/{vid}/lock",
                json={"session_ids": [lock_target["id"]], "locked": True},
                headers=hdrs,
            )

            r_prev = client.post(
                f"/api/v1/timetable/versions/{vid}/regenerate-preview",
                json={"scope": "CLASS", "target_division_id": be_div["id"], "allow_cross_class_resolution": False},
                headers=hdrs,
            )
            assert r_prev.status_code == 200, r_prev.text
            prev = r_prev.json()
            assert prev["feasible"] is True
            assert prev["locked_unchanged_count"] >= 1
            if prev["candidate_version_id"]:
                created_candidates.append(prev["candidate_version_id"])

            cand_proj = client.get(f"/api/v1/timetable/versions/{prev['candidate_version_id']}", headers=hdrs).json()
            # Locked BE session kept exact coordinates
            cand_lock = next(
                s for s in cand_proj["sessions"]
                if s["division_id"] == be_div["id"]
                and s["subject_name"] == lock_target["subject_name"]
                and s["practical_group_id"] == lock_target["practical_group_id"]
                and s["day_of_week"] == lock_target["day_of_week"]
                and s["start_period"] == lock_target["start_period"]
            )
            assert cand_lock["is_locked"] is True

            # Unrelated classes strictly preserved when allow_cross_class_resolution=False
            orig_other = sorted(
                (s["division_name"], s["subject_name"], s["practical_group_id"] or -1, s["day_of_week"], s["start_period"], s["room_id"])
                for s in proj["sessions"]
                if s["division_id"] != be_div["id"]
            )
            cand_other = sorted(
                (s["division_name"], s["subject_name"], s["practical_group_id"] or -1, s["day_of_week"], s["start_period"], s["room_id"])
                for s in cand_proj["sessions"]
                if s["division_id"] != be_div["id"]
            )
            assert orig_other == cand_other
    finally:
        _cleanup_versions([vid] + created_candidates)


def test_11_and_12_realtime_sync_and_reload_persistence(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test11_12")
    try:
        with TestClient(app) as client1:
            hdrs1 = _login(client1)
            sess, target_d, target_p, _ = _find_valid_lecture_move(client1, hdrs1, vid, "BE")
            if sess is None:
                # Clear 1 BE slot so a move is guaranteed available
                proj = client1.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs1).json()
                del_cand = next(s for s in proj["sessions"] if s["division_name"] == "BE" and s["session_type"] == "THEORY")
                client1.delete(f"/api/v1/timetable/sessions/{del_cand['id']}", headers=hdrs1)
                sess, target_d, target_p, _ = _find_valid_lecture_move(client1, hdrs1, vid, "BE")

            assert sess is not None
            r_mv = client1.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sess["id"], "day_of_week": target_d, "start_period": target_p, "dry_run": False},
                headers=hdrs1,
            )
            assert r_mv.status_code == 200
            r_lock = client1.post(
                f"/api/v1/timetable/versions/{vid}/lock",
                json={"session_ids": [sess["id"]], "locked": True},
                headers=hdrs1,
            )
            assert r_lock.status_code == 200
            p1 = r_lock.json()["projection"]

            # Verify Master, Class, Faculty, Lab filter views on the same single-source-of-truth projection
            master_hit = next(x for x in p1["sessions"] if x["id"] == sess["id"])
            class_hits = [x for x in p1["sessions"] if x["division_id"] == sess["division_id"] and x["id"] == sess["id"]]
            faculty_hits = [x for x in p1["sessions"] if x["faculty_id"] == sess["faculty_id"] and x["id"] == sess["id"]]
            room_hits = [x for x in p1["sessions"] if x["room_id"] == sess["room_id"] and x["id"] == sess["id"]]
            assert master_hit["day_of_week"] == target_d and master_hit["start_period"] == target_p and master_hit["is_locked"] is True
            assert len(class_hits) == 1 and len(faculty_hits) == 1 and len(room_hits) == 1

        # Test 12: Simulate fresh page reload with brand new TestClient
        with TestClient(app) as client2:
            hdrs2 = _login(client2)
            p2 = client2.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs2).json()
            reloaded = next(x for x in p2["sessions"] if x["id"] == sess["id"])
            assert reloaded["day_of_week"] == target_d
            assert reloaded["start_period"] == target_p
            assert reloaded["is_locked"] is True
    finally:
        _cleanup_versions([vid])


def test_13_undo_and_redo_restore_exact_state(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test13")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            sess, target_d, target_p, _ = _find_valid_lecture_move(client, hdrs, vid, "BE")
            if sess is None:
                # Consolidated V3 BE fills 30/30 slots with supplementary Project Phase; delete 1 supplementary slot to free space
                proj_cur = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
                sup_be = next(
                    (s for s in proj_cur["sessions"] if s["division_name"] == "BE" and s["requirement_id"] is None and not s["is_locked"]),
                    None,
                )
                if sup_be is not None:
                    assert client.delete(f"/api/v1/timetable/sessions/{sup_be['id']}", headers=hdrs).status_code == 200
                    sess, target_d, target_p, _ = _find_valid_lecture_move(client, hdrs, vid, "BE")
            assert sess is not None
            orig_day, orig_p = sess["day_of_week"], sess["start_period"]

            r_mv = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": sess["id"], "day_of_week": target_d, "start_period": target_p, "dry_run": False},
                headers=hdrs,
            )
            assert r_mv.status_code == 200
            assert r_mv.json()["projection"]["history"]["can_undo"] is True

            # Undo restores exact original coordinates (id may rotate during snapshot restore, so match by signature)
            r_undo = client.post(f"/api/v1/timetable/versions/{vid}/undo", headers=hdrs)
            assert r_undo.status_code == 200, r_undo.text
            undo_proj = r_undo.json()["projection"]
            assert undo_proj["history"]["can_redo"] is True
            restored = next(
                x for x in undo_proj["sessions"]
                if x["division_id"] == sess["division_id"] and x["subject_name"] == sess["subject_name"] and x["day_of_week"] == orig_day and x["start_period"] == orig_p
            )
            assert restored is not None

            # Redo reapplies exact move
            r_redo = client.post(f"/api/v1/timetable/versions/{vid}/redo", headers=hdrs)
            assert r_redo.status_code == 200, r_redo.text
            redo_proj = r_redo.json()["projection"]
            reapplied = next(
                x for x in redo_proj["sessions"]
                if x["division_id"] == sess["division_id"] and x["subject_name"] == sess["subject_name"] and x["day_of_week"] == target_d and x["start_period"] == target_p
            )
            assert reapplied is not None
    finally:
        _cleanup_versions([vid])


def test_14_rejected_move_keeps_database_atomic_unchanged(baseline_id: int):
    vid = _clone_draft_version(baseline_id, "Test14")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            before_proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            before_snapshot = copy.deepcopy(before_proj["sessions"])

            s1, s2 = [s for s in before_proj["sessions"] if s["division_name"] == "SE-A" and s["session_type"] == "THEORY"][:2]
            r_bad = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": s2["id"], "day_of_week": s1["day_of_week"], "start_period": s1["start_period"], "dry_run": False},
                headers=hdrs,
            )
            assert r_bad.status_code == 409

            after_proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()
            assert after_proj["sessions"] == before_snapshot
    finally:
        _cleanup_versions([vid])
