"""Comprehensive V16 Verification Suite: Official Exports, Cascading Rescheduling, Lab Heatmap & Advanced Test Mode."""
from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def _preserve_db_around_v16():
    db_path = Path(__file__).resolve().parents[1] / "backend" / "timetable.db"
    bak_path = Path(__file__).resolve().parents[1] / "backend" / "backups" / "_pytest_v16_restore_tmp.db"
    shutil.copy2(db_path, bak_path)
    yield
    app.dependency_overrides.clear()
    engine.dispose()
    if bak_path.exists():
        shutil.copy2(bak_path, db_path)
        bak_path.unlink(missing_ok=True)
from app.models.academic import AcademicTerm
from app.models.schedule import (
    ScheduleCommandHistory,
    ScheduleVersion,
    ScheduledSession,
    UnscheduledRequirement,
)
from app.models.system import AuditLog, SystemSetting
from app.seed.init_db import init_database
from app.services.scheduler_bridge import generate_and_persist_schedule

PROHIBITED_SHEETS = {"Validation Report", "Unscheduled & Metrics", "Subject Hours Report"}


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _ensure_baseline_id() -> int:
    init_database()
    db = SessionLocal()
    try:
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


def _clone_draft(base_version_id: int, label: str = "V16 Test") -> int:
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
            version_type="STANDARD",
            parent_version_id=base.id,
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
                    is_locked=False,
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


def _cleanup(version_ids: list[int], restore_pub_id: int | None = None) -> None:
    db = SessionLocal()
    try:
        if restore_pub_id is not None:
            db.query(ScheduleVersion).filter(ScheduleVersion.status == "PUBLISHED").update({"status": "ARCHIVED"})
            pub = db.query(ScheduleVersion).filter(ScheduleVersion.id == restore_pub_id).first()
            if pub:
                pub.status = "PUBLISHED"
        for vid in version_ids:
            db.query(ScheduleCommandHistory).filter(ScheduleCommandHistory.version_id == vid).delete(synchronize_session=False)
            db.query(UnscheduledRequirement).filter(UnscheduledRequirement.version_id == vid).delete(synchronize_session=False)
            db.query(ScheduledSession).filter(ScheduledSession.version_id == vid).delete(synchronize_session=False)
            db.query(AuditLog).filter(AuditLog.entity_type == "ScheduleVersion", AuditLog.entity_id == str(vid)).delete(synchronize_session=False)
            db.query(ScheduleVersion).filter(ScheduleVersion.id == vid).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _open_wb(content: bytes) -> openpyxl.Workbook:
    return openpyxl.load_workbook(io.BytesIO(content))


@pytest.fixture(scope="module")
def base_ver_id() -> int:
    return _ensure_baseline_id()


def test_1_to_6_independent_exports_and_official_reference_formatting(base_ver_id: int):
    with TestClient(app) as client:
        hdrs = _login(client)
        proj = client.get(f"/api/v1/timetable/versions/{base_ver_id}", headers=hdrs).json()

        # Test 1: Master Timetable workbook contains ONLY Master Timetable (no lab/faculty/report tabs)
        r_m = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/master", headers=hdrs)
        assert r_m.status_code == 200
        assert "ENTC_Master_Timetable.xlsx" in r_m.headers.get("content-disposition", "")
        wb_m = _open_wb(r_m.content)
        assert wb_m.sheetnames == ["Master Timetable"]
        assert not (set(wb_m.sheetnames) & PROHIBITED_SHEETS)

        # Test 2 & 6: TE-A Individual workbook + visual reference styling check
        te_a = next(d for d in proj["divisions"] if d["name"] == "TE-A")
        r_tea = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/division/{te_a['id']}", headers=hdrs)
        assert r_tea.status_code == 200
        assert "ENTC_TE_A_Timetable.xlsx" in r_tea.headers.get("content-disposition", "")
        wb_tea = _open_wb(r_tea.content)
        assert wb_tea.sheetnames == ["TE-A"]
        assert not (set(wb_tea.sheetnames) & PROHIBITED_SHEETS)

        ws = wb_tea["TE-A"]
        # Header matches official reference institutional layout & serif print styling
        header_vals = " ".join(
            str(ws.cell(r, c).value)
            for r in range(1, 4)
            for c in range(1, ws.max_column + 1)
            if ws.cell(r, c).value is not None
        )
        assert "Department of Electronics & Telecommunication" in str(ws["A1"].value)
        assert "TRINITY ACADEMY OF ENGINEERING" in str(ws["A3"].value)
        assert "TE A TIME TABLE" in header_vals
        assert ws["A1"].font.name == "Times New Roman"
        assert ws["A5"].font.name == "Times New Roman"
        assert ws["C5"].fill.fgColor.rgb in ("00FFFFFF", "FFFFFFFF")
        assert ws["C7"].fill.fgColor.rgb in ("00FFFFFF", "FFFFFFFF")
        assert ws["C5"].border.top.style == "thin"
        assert ws["C5"].border.top.color.rgb in ("00000000", "FF000000")
        assert ws.page_setup.orientation == ws.ORIENTATION_LANDSCAPE
        assert ws.page_setup.fitToWidth == 1

        # Verify Day-Row x Period-Column structure, two narrow vertical BREAK columns (E & H), & Legends + Signature area
        merged_coords = {str(r) for r in ws.merged_cells.ranges}
        assert str(ws["A5"].value) == "Time"
        assert str(ws["A6"].value) == "Day"
        assert str(ws["B5"].value) == "Class"
        assert str(ws["E5"].value) == "B\nR\nE\nA\nK"
        assert str(ws["H5"].value) == "B\nR\nE\nA\nK"
        assert "E5:E11" in merged_coords
        assert "H5:H11" in merged_coords
        assert ws.column_dimensions["E"].width < 6.0
        assert ws.column_dimensions["H"].width < 6.0
        assert "00FFFFFF" in (ws["E5"].fill.fgColor.rgb or "").upper() or "FFFFFFFF" in (ws["E5"].fill.fgColor.rgb or "").upper()
        all_cell_texts = " ".join(
            str(ws.cell(r, c).value)
            for r in range(1, ws.max_row + 1)
            for c in range(1, ws.max_column + 1)
            if ws.cell(r, c).value is not None
        )
        assert "LONG BREAK   |" not in all_cell_texts
        assert "SHORT BREAK   |" not in all_cell_texts
        assert "Name of Subject" in all_cell_texts
        assert "Name of faculty" in all_cell_texts
        # Default selection keeps Subject & Faculty summaries ON while signatures stay optional (unchecked)
        assert "Time Table In Charge" not in all_cell_texts

        # Checking all 3 signatures independently renders all 3 signature titles + image cleanly
        r_div_sigs = client.get(
            f"/api/v1/timetable/versions/{base_ver_id}/export/division/{te_a['id']}"
            "?include_tt_incharge_sig=true&include_hod_sig=true&include_dean_sig=true",
            headers=hdrs,
        )
        assert r_div_sigs.status_code == 200
        ws_sigs = _open_wb(r_div_sigs.content)["TE-A"]
        assert len(getattr(ws_sigs, "_images", [])) >= 1
        sig_texts = " ".join(
            str(ws_sigs.cell(r, c).value)
            for r in range(1, ws_sigs.max_row + 1)
            for c in range(1, ws_sigs.max_column + 1)
            if ws_sigs.cell(r, c).value is not None
        )
        assert "Time Table In Charge" in sig_texts
        assert "HOD (E&TC)" in sig_texts
        assert "Dean Academics" in sig_texts

        # Test 3 & 5: Common Labs + Individual Lab export exclude classes, faculty tabs, and report sheets
        r_clab = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/labs/common", headers=hdrs)
        assert r_clab.status_code == 200
        assert "ENTC_Common_Laboratory_Timetable.xlsx" in r_clab.headers.get("content-disposition", "")
        wb_clab = _open_wb(r_clab.content)
        assert wb_clab.sheetnames == ["Common Laboratory"]
        assert not (set(wb_clab.sheetnames) & PROHIBITED_SHEETS)

        lab_329 = next(l for l in proj["labs"] if l["code"] == "329")
        r_l329 = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/lab/{lab_329['id']}", headers=hdrs)
        assert r_l329.status_code == 200
        assert "ENTC_Lab_329_Timetable.xlsx" in r_l329.headers.get("content-disposition", "")
        wb_l329 = _open_wb(r_l329.content)
        assert wb_l329.sheetnames == ["Lab 329"]
        assert not (set(wb_l329.sheetnames) & PROHIBITED_SHEETS)

        # Test 4 & 5: Individual & Consolidated Faculty exports
        tgt = next(f for f in proj["faculty"] if f["code"] == "TGT")
        r_tgt = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/faculty/{tgt['id']}", headers=hdrs)
        assert r_tgt.status_code == 200
        assert "ENTC_Faculty_TGT_Timetable.xlsx" in r_tgt.headers.get("content-disposition", "")
        wb_tgt = _open_wb(r_tgt.content)
        assert wb_tgt.sheetnames == ["TGT"]
        assert not (set(wb_tgt.sheetnames) & PROHIBITED_SHEETS)
        ws_tgt = wb_tgt["TGT"]
        tgt_text = " ".join(
            str(ws_tgt.cell(r, c).value)
            for r in range(1, ws_tgt.max_row + 1)
            for c in range(1, 12)
            if ws_tgt.cell(r, c).value is not None
        )
        assert "Dr. T. G. Thite" in tgt_text or "TGT" in tgt_text
        assert "Free Periods" in tgt_text

        r_all_fac = client.get(f"/api/v1/timetable/versions/{base_ver_id}/export/faculty/consolidated", headers=hdrs)
        assert r_all_fac.status_code == 200
        wb_all_fac = _open_wb(r_all_fac.content)
        assert "Master Timetable" not in wb_all_fac.sheetnames
        assert not (set(wb_all_fac.sheetnames) & PROHIBITED_SHEETS)


def test_7_8_9_16_17_cascading_move_into_occupied_slot_batches_locks_and_sync(base_ver_id: int):
    vid = _clone_draft(base_ver_id, "CascadeSuite")
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            proj = client.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs).json()

            # Pick a TE-A afternoon practical block and drag it into an OCCUPIED TE-A morning slot (P1-P2 on a day where TE-A already has P1-P2 lectures)!
            # Or drag a TE-A practical onto another day's afternoon/morning slot that already contains lectures/labs!
            te_a_pracs = [s for s in proj["sessions"] if s["division_name"] == "TE-A" and s["session_type"] == "PRACTICAL" and s["duration_periods"] == 2]
            src_pr = next((s for s in te_a_pracs if s["start_period"] >= 3), te_a_pracs[0])
            src_day = src_pr["day_of_week"]
            # Find another day where TE-A already has a lecture OR morning PR at an occupied P1 or P3 slot
            target_day = next(d for d in range(5) if d != src_day)
            target_period = 1 if src_pr["start_period"] >= 3 else 3

            # Lock a completely unrelated BE session to verify locks remain untouched (Test 9)
            be_lock = next(s for s in proj["sessions"] if s["division_name"] == "BE")
            assert client.post(
                f"/api/v1/timetable/versions/{vid}/lock",
                json={"session_ids": [be_lock["id"]], "locked": True},
                headers=hdrs,
            ).status_code == 200

            # Test 7: Dry-run with allow_cascade=True should resolve occupied destination automatically (CASCADE_REQUIRED)
            r_dry = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={
                    "session_id": src_pr["id"],
                    "day_of_week": target_day,
                    "start_period": target_period,
                    "move_coordinated": True,
                    "allow_cascade": True,
                    "dry_run": True,
                },
                headers=hdrs,
            )
            assert r_dry.status_code == 200, r_dry.text
            val = r_dry.json()["validation"]
            assert val["allowed"] is True
            assert val["category"] == "CASCADE_REQUIRED"
            assert val["cascade_moved_count"] >= 2  # Source batches + displaced destination session(s)

            # Apply the cascading move atomically
            r_app = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={
                    "session_id": src_pr["id"],
                    "day_of_week": target_day,
                    "start_period": target_period,
                    "move_coordinated": True,
                    "allow_cascade": True,
                    "dry_run": False,
                },
                headers=hdrs,
            )
            assert r_app.status_code == 200, r_app.text
            after_proj = r_app.json()["projection"]

            # Test 15 & 16: Full hard validation passes + Master/Division/Faculty/Lab sync!
            assert after_proj["cross_check"]["passed"] is True, after_proj["cross_check"]["hard_conflicts"]
            assert after_proj["version"]["total_scheduled_hours"] == proj["version"]["total_scheduled_hours"]

            # Test 8: All 3 coordinated batches of source practical moved together!
            moved_batches = [
                s for s in after_proj["sessions"]
                if s["division_id"] == src_pr["division_id"]
                and s["day_of_week"] == target_day
                and s["start_period"] == target_period
                and s["session_type"] == "PRACTICAL"
            ]
            assert len(moved_batches) == 3

            # Test 9: Locked BE block stayed at exact slot & room
            locked_after = next(s for s in after_proj["sessions"] if s["id"] == be_lock["id"])
            assert (locked_after["day_of_week"], locked_after["start_period"], locked_after["room_id"]) == (
                be_lock["day_of_week"], be_lock["start_period"], be_lock["room_id"]
            )

            # Moving a locked block still rejects and suggests/fails cleanly
            r_locked_err = client.post(
                f"/api/v1/timetable/versions/{vid}/move",
                json={"session_id": be_lock["id"], "day_of_week": (be_lock["day_of_week"] + 1) % 5, "start_period": 5, "allow_cascade": True, "dry_run": False},
                headers=hdrs,
            )
            assert r_locked_err.status_code == 409

        # Test 17: Fresh client session confirms cascaded changes persisted in DB!
        with TestClient(app) as client_reload:
            hdrs2 = _login(client_reload)
            reloaded = client_reload.get(f"/api/v1/timetable/versions/{vid}", headers=hdrs2).json()
            reloaded_batches = [
                s for s in reloaded["sessions"]
                if s["division_id"] == src_pr["division_id"]
                and s["day_of_week"] == target_day
                and s["start_period"] == target_period
                and s["session_type"] == "PRACTICAL"
            ]
            assert len(reloaded_batches) == 3
    finally:
        _cleanup([vid])


def test_10_11_12_13_14_15_advanced_test_mode_utilization_and_recovery(base_ver_id: int):
    created_ids: list[int] = []
    try:
        with TestClient(app) as client:
            hdrs = _login(client)
            orig_pub = client.get(f"/api/v1/timetable/versions/{base_ver_id}", headers=hdrs).json()

            # Test 13: Verify Laboratory Utilization math & 5x6 heatmap matrix
            lu = orig_pub["occupancy"]["lab_utilization"]
            assert lu is not None
            assert lu["total_available_hours"] == len(orig_pub["labs"]) * 30
            assert lu["occupied_hours"] + lu["unused_hours"] == lu["total_available_hours"]
            expected_pct = round((lu["occupied_hours"] / lu["total_available_hours"]) * 100.0, 1)
            assert lu["overall_utilization_pct"] == expected_pct
            assert all(len(lr["heatmap"]) == 30 for lr in lu["labs"])

            # Test 10 & 14: Run Advanced Test Mode reorganization (reorganizes unlocked, optimizes lab util & faculty load)
            r_test = client.post(
                "/api/v1/timetable/advanced-test/generate",
                json={
                    "base_version_id": base_ver_id,
                    "mode": "OVERWRITE",
                    "name": "Test Mode Balanced Optimization",
                    "optimize_lab_utilization": True,
                    "target_lab_utilization_pct": 50.0,
                    "balance_faculty_workload": True,
                    "minimize_changes": False,
                    "random_seed": 202,
                    "max_time_seconds": 30,
                },
                headers=hdrs,
            )
            assert r_test.status_code == 200, r_test.text
            res_test = r_test.json()
            assert res_test["feasible"] is True
            test_vid = res_test["test_version_id"]
            created_ids.append(test_vid)

            # Verify approved baseline remained untouched while experimental sandbox was generated
            still_pub = client.get(f"/api/v1/timetable/versions/{base_ver_id}", headers=hdrs).json()
            assert still_pub["version"]["status"] == orig_pub["version"]["status"]
            assert still_pub["version"]["is_approved"] == orig_pub["version"]["is_approved"]

            test_proj = client.get(f"/api/v1/timetable/versions/{test_vid}", headers=hdrs).json()
            assert test_proj["version"]["version_type"] == "EXPERIMENTAL"
            assert test_proj["cross_check"]["passed"] is True, test_proj["cross_check"]["hard_conflicts"]
            # Test 12: Verify faculty metrics & all hard rules pass
            assert test_proj["cross_check"]["checks"]["zero_faculty_conflicts"] is True
            assert test_proj["cross_check"]["checks"]["max_2_practical_slots_per_day"] is True
            assert test_proj["cross_check"]["checks"]["min_3_lecture_only_mornings"] is True

            # Test 11 & 15: Approve Experimental -> creates new PUBLISHED version, preserving old version for restore!
            r_apply = client.post(f"/api/v1/timetable/versions/{test_vid}/apply-experimental", headers=hdrs)
            assert r_apply.status_code == 200, r_apply.text
            promoted = r_apply.json()
            created_ids.append(promoted["version"]["id"])
            assert promoted["version"]["status"] == "PUBLISHED"
            assert promoted["version"]["version_type"] == "STANDARD"

            # Restore original approved timetable cleanly!
            r_rest = client.post(f"/api/v1/timetable/versions/{base_ver_id}/restore", headers=hdrs)
            assert r_rest.status_code == 200, r_rest.text
            restored = r_rest.json()
            assert restored["version"]["id"] == base_ver_id
            assert restored["version"]["status"] == "PUBLISHED"
    finally:
        _cleanup(created_ids, restore_pub_id=base_ver_id)
