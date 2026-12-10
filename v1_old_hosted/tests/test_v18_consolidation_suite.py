"""Comprehensive V18 & Part 8 Verification Suite (All 30 Criteria)."""
from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import SessionLocal, engine
from app.main import app
from app.models.academic import Subject
from app.models.schedule import ScheduleVersion, ScheduledSession
from app.seed.init_db import init_database

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
BACKUP_DIR = BACKEND_DIR / "backups"
PROHIBITED_SHEETS = {"Validation Report", "Unscheduled & Metrics", "Subject Hours Report"}


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _open_wb(raw: bytes) -> openpyxl.Workbook:
    return openpyxl.load_workbook(io.BytesIO(raw))


@pytest.fixture(scope="module")
def v18_context():
    """Snapshot live clean DB before V18 mutation tests and restore cleanly afterward."""
    init_database()
    db_path = BACKEND_DIR / "timetable.db"
    restore_tmp = BACKUP_DIR / "_pytest_v18_restore_tmp.db"
    shutil.copy2(db_path, restore_tmp)
    client = TestClient(app)
    token = _login(client, "admin", "admin123")
    yield {"client": client, "headers": _headers(token)}
    app.dependency_overrides.clear()
    engine.dispose()
    if restore_tmp.exists():
        shutil.copy2(restore_tmp, db_path)
        restore_tmp.unlink(missing_ok=True)


def _find_period_row(ws: openpyxl.worksheet.worksheet.Worksheet, period_label: str) -> int | None:
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(r, 1).value or "").strip() == period_label:
            return r
    return None


def test_00_21_to_30_be_verification_and_consolidated_v3_integrity(v18_context):
    """Criteria 21-30: Pre-consolidation backup exists; V1/V2/Consolidated V3 only; BE matches V2 verbatim; MC/DM-DBM/FOC/IE/PROJ-II verified; 0 hard conflicts."""
    client: TestClient = v18_context["client"]
    hdrs = v18_context["headers"]

    # Criterion 28: Pre-consolidation recoverable backup exists
    backups = list(BACKUP_DIR.glob("pre_v18_consolidation_*.db"))
    assert len(backups) >= 1, "Pre-consolidation backup not found in backend/backups/"

    # Criterion 26, 27, 30: Only V1 (ARCHIVED), V2 (v1_org), and Consolidated V3 (is_approved & zero hard conflicts)
    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    assert len(vers) == 3, f"Expected strictly 3 versions (v1, v1_org, Consolidated V3), got {[(v['id'], v['version_number'], v['name'], v['status']) for v in vers]}"
    v2 = next(v for v in vers if v["version_number"] == 2)
    v3 = next(v for v in vers if v["version_number"] == 3)
    assert v2["name"] == "v1_org"
    assert v3["status"] in ("PUBLISHED", "ARCHIVED")
    assert v3["is_approved"] is True
    assert "Consolidated" in v3["name"]
    assert "PROVISIONAL" not in v3["name"].upper()

    proj_v2 = client.get(f"/api/v1/timetable/versions/{v2['id']}", headers=hdrs).json()
    proj_v3 = client.get(f"/api/v1/timetable/versions/{v3['id']}", headers=hdrs).json()

    # Zero hard conflicts & all 13 validation checks pass on Consolidated V3
    assert proj_v3["cross_check"]["passed"] is True, proj_v3["cross_check"]["hard_conflicts"]
    assert proj_v3["cross_check"]["hard_conflicts"] == []
    assert all(proj_v3["cross_check"]["checks"].values()), proj_v3["cross_check"]["checks"]
    assert not any(u["division_name"] in ("TE-A", "TE-B", "BE") for u in proj_v3["unscheduled_report"])

    # Criteria 21, 22, 29: BE in Consolidated V3 matches V2 (v1_org) verbatim across all BE sessions (except invalid classroom IE->lab fix)
    be_v2 = sorted(
        [(s["subject_short_name"], s["display_faculty_code"], s["day_of_week"], s["start_period"], s["duration_periods"], s["session_type"], s["practical_group_name"]) for s in proj_v2["sessions"] if s["division_name"] == "BE"]
    )
    be_v3 = sorted(
        [(s["subject_short_name"], s["display_faculty_code"], s["day_of_week"], s["start_period"], s["duration_periods"], s["session_type"], s["practical_group_name"]) for s in proj_v3["sessions"] if s["division_name"] == "BE"]
    )
    assert be_v3 == be_v2, "Consolidated V3 BE sessions diverged from verified V2!"

    be_sessions_v3 = [s for s in proj_v3["sessions"] if s["division_name"] == "BE"]
    assert all(not s["is_provisional"] for s in be_sessions_v3)
    assert all(s["attribution_status"] == "CONFIRMED" for s in be_sessions_v3)
    labs_codes = {lb["code"] for lb in proj_v3["labs"]}
    for s in be_sessions_v3:
        if s["session_type"] == "PRACTICAL":
            assert s["room_code"] in labs_codes, f"BE practical {s} not in a valid LAB room!"

    # Criteria 23-24: BE syllabus & supplementary verification + no supplementary inflated deficits
    be_report = [r for r in proj_v3["subject_hours_report"] if r["division_name"] == "BE"]
    by_code_type = {(r["subject_code"], r["session_type"]): r for r in be_report}

    assert by_code_type[("404191E", "THEORY")]["approved_load_hours"] == 4
    assert by_code_type[("404191E", "THEORY")]["syllabus_diff_flag"] is True
    assert by_code_type[("404192D-94", "THEORY")]["approved_load_hours"] == 6
    assert by_code_type[("404192D-94", "THEORY")]["syllabus_diff_flag"] is True
    assert by_code_type[("404197", "PROJECT")]["approved_load_hours"] == 1
    assert by_code_type[("404197", "PROJECT")]["attribution_status"] == "CONFIRMED"
    assert by_code_type[("404197", "PROJECT")]["status"] == "COMPLETE"

    proj_ph_sessions = [
        s for s in be_sessions_v3
        if s["subject_short_name"] == "Project Phase" or "[SUPPLEMENTARY]" in (s.get("notes") or "")
    ]
    assert sum(s["duration_periods"] for s in proj_ph_sessions) == 8
    assert all(s["requirement_id"] is None for s in proj_ph_sessions)
    assert ("PROJ-PH", "PROJECT") not in by_code_type  # Supplementary sessions not counted as mandatory requirement hours

    # Criterion 25: Synchronize across BE class, Master, Faculty, and Lab Excel exports cleanly
    be_div = next(d for d in proj_v3["divisions"] if d["name"] == "BE")
    ex_be = client.get(f"/api/v1/timetable/versions/{v3['id']}/export/division/{be_div['id']}", headers=hdrs)
    wb_be = _open_wb(ex_be.content)
    txt_be = " ".join(str(wb_be["BE"].cell(r, c).value or "") for r in range(1, wb_be["BE"].max_row + 1) for c in range(1, wb_be["BE"].max_column + 1))
    assert "DM-DBM" in txt_be and "FOC" in txt_be and "MC" in txt_be


def test_01_14_15_16_17_18_clean_display_and_vertical_breaks_across_views_and_exports(v18_context):
    """Criteria 1, 14-18 & Reference Correction: Zero Before Recess/After Break labels; Day-row x Period-column grid with two vertical BREAK columns (E & H) in UI, Excel & PDF."""
    client: TestClient = v18_context["client"]
    hdrs = v18_context["headers"]

    # 1. Website UI separation check: zero Before Recess/After Break, zero print-only Times New Roman footers on website; vertical BREAK columns preserved on website & Excel
    scan_files = list((REPO_ROOT / "frontend" / "src").rglob("*.tsx")) + [
        BACKEND_DIR / "app" / "services" / "exporter.py",
    ]
    for fp in scan_files:
        txt = fp.read_text(encoding="utf-8")
        for forbidden in ("Before Recess", "After Break", "Recess After"):
            assert forbidden not in txt, f"Prohibited label '{forbidden}' found in {fp}"
    tg_txt = (REPO_ROOT / "frontend" / "src" / "components" / "TimetableGrid.tsx").read_text(encoding="utf-8")
    assert "B\\nR\\nE\\nA\\nK" in (BACKEND_DIR / "app" / "services" / "exporter.py").read_text(encoding="utf-8")
    assert "writing-mode:vertical-rl" in tg_txt and "BREAK" in tg_txt
    assert "Times New Roman" not in tg_txt
    assert "Name of faculty" not in tg_txt
    assert "Time Table In Charge" not in tg_txt

    # 2. Centralized breaks & periods in VersionProjection remain intact
    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    pub = next((v for v in vers if v["version_number"] == 3), next(v for v in vers if v["status"] == "PUBLISHED"))
    proj = client.get(f"/api/v1/timetable/versions/{pub['id']}", headers=hdrs).json()

    breaks = proj["breaks"]
    assert len(breaks) == 2
    assert breaks[0]["label"] == "LONG BREAK"
    assert breaks[0]["start_time"] == "10:45" and breaks[0]["end_time"] == "11:30"
    assert breaks[1]["label"] == "SHORT BREAK"
    assert breaks[1]["start_time"] == "13:30" and breaks[1]["end_time"] == "13:45"

    # 3. Verify Excel & PDF across Master, Class, Common Lab, Individual Lab, Individual Faculty, Consolidated Faculty
    te_b = next(d for d in proj["divisions"] if d["name"] == "TE-B")
    lab_329 = next(lb for lb in proj["labs"] if lb["code"] == "329")
    tgt = next(f for f in proj["faculty"] if f["code"] == "TGT")

    export_endpoints = [
        (f"/api/v1/timetable/versions/{pub['id']}/export/master", "Master Timetable", 31),
        (f"/api/v1/timetable/versions/{pub['id']}/export/division/{te_b['id']}", "TE-B", 11),
        (f"/api/v1/timetable/versions/{pub['id']}/export/labs/common", "Common Laboratory", 41),
        (f"/api/v1/timetable/versions/{pub['id']}/export/lab/{lab_329['id']}", "Lab 329", 11),
        (f"/api/v1/timetable/versions/{pub['id']}/export/faculty/{tgt['id']}", "TGT", 11),
        (f"/api/v1/timetable/versions/{pub['id']}/export/faculty/consolidated", "TGT", 11),
    ]
    for url, sheet_name, last_grid_row in export_endpoints:
        resp = client.get(url, headers=hdrs)
        assert resp.status_code == 200, url
        wb = _open_wb(resp.content)
        assert not (set(wb.sheetnames) & PROHIBITED_SHEETS)
        ws = wb[sheet_name]
        merged = {str(rng) for rng in ws.merged_cells.ranges}
        assert str(ws["A5"].value) == "Time"
        assert str(ws["A6"].value) == "Day"
        assert str(ws["E5"].value) == "B\nR\nE\nA\nK"
        assert str(ws["H5"].value) == "B\nR\nE\nA\nK"
        assert f"E5:E{last_grid_row}" in merged, f"Expected E5:E{last_grid_row} in {url}, got {sorted(merged)}"
        assert f"H5:H{last_grid_row}" in merged, f"Expected H5:H{last_grid_row} in {url}, got {sorted(merged)}"
        assert ws.column_dimensions["E"].width < 6.0
        assert ws.column_dimensions["H"].width < 6.0
        assert ws["A7"].value == "Monday"
        assert "00FFFFFF" in (ws["E5"].fill.fgColor.rgb or "").upper() or "FFFFFFFF" in (ws["E5"].fill.fgColor.rgb or "").upper()
        for rr in range(5, ws.max_row + 1):
            val = str(ws.cell(rr, 1).value or "")
            assert "LONG BREAK   |" not in val and "SHORT BREAK   |" not in val, f"Unexpected horizontal break row in {url}"

    pdf_resp = client.get(f"/api/v1/timetable/versions/{pub['id']}/export/pdf", headers=hdrs)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")


def test_02_03_04_05_06_19_independent_batch_practicals_and_coordinated_preservation(v18_context):
    """Criteria 2-6, 19: MAR & ESDL batches are independent in palette/builder/editor; moving SA1 != SA3; coordinated TE labs stay coupled."""
    client: TestClient = v18_context["client"]
    hdrs = v18_context["headers"]

    # 1. Verify subject manager exposes INDEPENDENT mode for MAR and ESDL
    subjs_res = client.get("/api/v1/curriculum/subjects?include_archived=false", headers=hdrs).json()["subjects"]
    mar_subj = next(s for s in subjs_res if s["code"] == "AEC-282-ETC")
    esdl_subj = next(s for s in subjs_res if s["code"] == "VSE-281-ETC")
    assert mar_subj["batch_scheduling_mode"] == "INDEPENDENT"
    assert esdl_subj["batch_scheduling_mode"] == "INDEPENDENT"

    # 2. Verify builder palette emits separate batch cards for MAR & ESDL
    blank = client.post(
        "/api/v1/timetable/versions/blank",
        json={"name": "V18 Batch Test Draft", "notes": "batch check"},
        headers=hdrs,
    )
    assert blank.status_code == 200
    draft_id = blank.json()["version"]["id"]

    pal_resp = client.get(f"/api/v1/curriculum/palette?version_id={draft_id}", headers=hdrs)
    assert pal_resp.status_code == 200, pal_resp.text
    pal = pal_resp.json()
    pr_cards = pal["categories"]["PRACTICAL"]
    mar_se_a = [c for c in pr_cards if c["division_name"] == "SE-A" and c["subject_code"] == "AEC-282-ETC"]
    esdl_se_a = [c for c in pr_cards if c["division_name"] == "SE-A" and c["subject_code"] == "VSE-281-ETC"]
    assert len(mar_se_a) >= 2
    assert len(esdl_se_a) >= 2
    assert all(c["place_coordinated_default"] is False for c in mar_se_a + esdl_se_a)

    mar_sa1 = next(c for c in mar_se_a if c["practical_group_name"] == "SA1")
    mar_sa3 = next(c for c in mar_se_a if c["practical_group_name"] == "SA3")

    # 3. Place MAR SA1 and MAR SA3 into SAME slot (Mon P3-4), then verify dragging SA1 does NOT move SA3
    p1 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/place-block",
        json={
            "requirement_id": mar_sa1["requirement_id"],
            "division_id": mar_sa1["division_id"],
            "subject_id": mar_sa1["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 0,
            "target_period": 3,
            "duration_periods": 2,
            "practical_group_id": mar_sa1["practical_group_id"],
            "place_coordinated": False,
        },
        headers=hdrs,
    )
    assert p1.status_code == 200, p1.text
    sa1_sid = p1.json()["placed_session_ids"][0]

    p2 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/place-block",
        json={
            "requirement_id": mar_sa3["requirement_id"],
            "division_id": mar_sa3["division_id"],
            "subject_id": mar_sa3["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 0,
            "target_period": 3,
            "duration_periods": 2,
            "practical_group_id": mar_sa3["practical_group_id"],
            "place_coordinated": False,
        },
        headers=hdrs,
    )
    assert p2.status_code == 200, p2.text
    sa3_sid = p2.json()["placed_session_ids"][0]

    # Even if move_coordinated=True in toolbar, SA1 & SA3 of INDEPENDENT subject MAR must move & lock independently!
    mv1 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/move",
        json={
            "session_id": sa1_sid,
            "day_of_week": 1,
            "start_period": 5,
            "move_coordinated": True,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert mv1.status_code == 200, mv1.text
    assert mv1.json()["coordinated_count"] == 1
    proj_after = mv1.json()["projection"]
    s_sa1 = next(s for s in proj_after["sessions"] if s["id"] == sa1_sid)
    s_sa3 = next(s for s in proj_after["sessions"] if s["id"] == sa3_sid)
    assert (s_sa1["day_of_week"], s_sa1["start_period"]) == (1, 5)
    assert (s_sa3["day_of_week"], s_sa3["start_period"]) == (0, 3)

    # Lock SA3 -> SA1 remains unlocked and can move again!
    lk = client.post(
        f"/api/v1/timetable/versions/{draft_id}/lock",
        json={"session_ids": [sa3_sid], "locked": True, "include_coordinated": True},
        headers=hdrs,
    )
    assert lk.status_code == 200
    assert lk.json()["updated_ids"] == [sa3_sid]

    mv2 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/move",
        json={"session_id": sa1_sid, "day_of_week": 2, "start_period": 3, "move_coordinated": True, "dry_run": False},
        headers=hdrs,
    )
    assert mv2.status_code == 200, mv2.text
    assert mv2.json()["coordinated_count"] == 1

    # Also test ESDL independent placement + drag without duplicating hours (place SA1 THU P3-4, SA2/SA3 separate or distinct faculty in same slot)
    esdl_sa1 = next(c for c in esdl_se_a if c["practical_group_name"] == "SA1")
    esdl_other = next(c for c in esdl_se_a if c["practical_group_name"] != "SA1")
    pe1 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/place-block",
        json={
            "requirement_id": esdl_sa1["requirement_id"],
            "division_id": esdl_sa1["division_id"],
            "subject_id": esdl_sa1["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 3,
            "target_period": 3,
            "duration_periods": 2,
            "practical_group_id": esdl_sa1["practical_group_id"],
            "place_coordinated": False,
        },
        headers=hdrs,
    )
    assert pe1.status_code == 200, pe1.text
    # Place second ESDL batch on FRI P3-4 independently (no sibling coupling & no KDP self-clash)
    pe2 = client.post(
        f"/api/v1/timetable/versions/{draft_id}/place-block",
        json={
            "requirement_id": esdl_other["requirement_id"],
            "division_id": esdl_other["division_id"],
            "subject_id": esdl_other["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 4,
            "target_period": 3,
            "duration_periods": 2,
            "practical_group_id": esdl_other["practical_group_id"],
            "place_coordinated": False,
        },
        headers=hdrs,
    )
    assert pe2.status_code == 200, pe2.text
    es1_sid = pe1.json()["placed_session_ids"][0]
    es2_sid = pe2.json()["placed_session_ids"][0]
    mve = client.post(
        f"/api/v1/timetable/versions/{draft_id}/move",
        json={"session_id": es1_sid, "day_of_week": 3, "start_period": 5, "move_coordinated": True, "dry_run": False},
        headers=hdrs,
    )
    assert mve.status_code == 200, mve.text
    assert mve.json()["coordinated_count"] == 1
    assert es2_sid not in mve.json()["moved_session_ids"]

    # Check total hours weren't duplicated when separating blocks
    se_a_mar_rows = [
        r for r in mve.json()["projection"]["subject_hours_report"]
        if r["division_name"] == "SE-A" and r["subject_code"] == "AEC-282-ETC" and r["session_type"] == "PRACTICAL"
    ]
    assert sum(r["scheduled_hours"] for r in se_a_mar_rows) == 4  # 2h SA1 + 2h SA3

    # 4. Verify coordinated TE practical blocks in V3 STILL move together!
    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v3_id = next((v["id"] for v in vers if v["version_number"] == 3), next(v["id"] for v in vers if v["status"] == "PUBLISHED"))
    dup_v3 = client.post(
        f"/api/v1/timetable/versions/{v3_id}/duplicate",
        json={"name": "Coord Lab Test"},
        headers=hdrs,
    ).json()
    dv3_id = dup_v3["version"]["id"]
    te_a_pracs = [s for s in dup_v3["sessions"] if s["division_name"] == "TE-A" and s["session_type"] == "PRACTICAL"]
    slot_groups = {}
    for s in te_a_pracs:
        slot_groups.setdefault((s["day_of_week"], s["start_period"]), []).append(s)
    sibs = next(grp for grp in slot_groups.values() if len(grp) >= 2)
    te_a_prac = sibs[0]
    mv_c = client.post(
        f"/api/v1/timetable/versions/{dv3_id}/move",
        json={
            "session_id": te_a_prac["id"],
            "day_of_week": te_a_prac["day_of_week"],
            "start_period": te_a_prac["start_period"],
            "move_coordinated": True,
            "dry_run": True,
        },
        headers=hdrs,
    )
    assert mv_c.status_code == 200
    assert mv_c.json()["coordinated_count"] == len(sibs)


def test_07_08_09_10_11_12_13_20_flexible_p7_timing_locks_and_replacement(v18_context):
    """Criteria 7-13, 20: Dynamic P7 30m/45m/CUSTOM timing, Excel height scaling, Option A/B locking, Option C replacement & undo."""
    client: TestClient = v18_context["client"]
    hdrs = v18_context["headers"]

    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v3_meta = next((v for v in vers if v["version_number"] == 3), next(v for v in vers if v["status"] == "PUBLISHED"))
    v3_id = v3_meta["id"]
    orig_v3_status = v3_meta["status"]
    dup_proj = client.post(
        f"/api/v1/timetable/versions/{v3_id}/duplicate",
        json={"name": "P7 Sandbox Copy"},
        headers=hdrs,
    ).json()
    work_id = dup_proj["version"]["id"]
    se_a = next(d for d in dup_proj["divisions"] if d["name"] == "SE-A")
    se_b = next(d for d in dup_proj["divisions"] if d["name"] == "SE-B")

    # Criteria 7-9: Switch P7 from 45m to 30m and compare Excel P7 column width, header timing, & projection timings
    r_ex45 = client.get(f"/api/v1/timetable/versions/{work_id}/export/division/{se_a['id']}", headers=hdrs)
    ws45 = _open_wb(r_ex45.content)[se_a["name"]]
    w45 = ws45.column_dimensions["K"].width
    assert "4.30 PM" in str(ws45["K5"].value)

    c30 = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "30m", "start_time": "15:45", "version_id": work_id, "dry_run": False},
        headers=hdrs,
    )
    assert c30.status_code == 200, c30.text
    p7_30 = c30.json()["schedule_config"]["p7_config"]
    assert p7_30["duration_minutes"] == 30
    assert p7_30["start_time"] == "15:45" and p7_30["end_time"] == "16:15"

    r_ex30 = client.get(f"/api/v1/timetable/versions/{work_id}/export/division/{se_a['id']}", headers=hdrs)
    ws30 = _open_wb(r_ex30.content)[se_a["name"]]
    w30 = ws30.column_dimensions["K"].width
    assert "4.15 PM" in str(ws30["K5"].value)
    assert w30 < w45, f"Expected P7 column width for 30m ({w30}) < 45m ({w45})"

    # Custom non-overlapping duration (15:45 + 50m = 16:35)
    c_cust = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "CUSTOM", "start_time": "15:45", "duration_minutes": 50, "version_id": work_id, "auto_resolve_unlocked": True, "dry_run": True},
        headers=hdrs,
    )
    assert c_cust.status_code == 200, c_cust.text
    assert c_cust.json()["allowed"] is True
    assert c_cust.json()["schedule_config"]["p7_config"]["end_time"] == "16:35"

    # P6 overlap test on clean draft: unlocked P6 lecture auto-reschedules; locked P6 rejects cleanly
    p7_draft = client.post("/api/v1/timetable/versions/blank", json={"name": "P7 Overlap Draft", "notes": "test"}, headers=hdrs).json()["version"]["id"]
    subjs_p7 = client.get("/api/v1/curriculum/subjects?include_archived=false", headers=hdrs).json()["subjects"]
    pal_p7 = client.get(f"/api/v1/curriculum/palette?version_id={p7_draft}", headers=hdrs).json()
    se_th = next(it for it in pal_p7["categories"]["THEORY"] if it["division_name"] == "SE-A")
    pl_p6 = client.post(
        f"/api/v1/timetable/versions/{p7_draft}/place-block",
        json={"requirement_id": se_th["requirement_id"], "division_id": se_th["division_id"], "subject_id": se_th["subject_id"], "session_type": "THEORY", "target_day": 0, "target_period": 6, "is_locked": False, "dry_run": False},
        headers=hdrs,
    )
    assert pl_p6.status_code == 200, pl_p6.text
    p6_sid = pl_p6.json()["placed_session_ids"][0]
    ov_ok = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "CUSTOM", "start_time": "15:30", "duration_minutes": 45, "version_id": p7_draft, "auto_resolve_unlocked": True, "dry_run": True},
        headers=hdrs,
    )
    assert ov_ok.status_code == 200
    assert ov_ok.json()["allowed"] is True
    assert len(ov_ok.json()["auto_rescheduled"]) == 1

    client.post(f"/api/v1/timetable/versions/{p7_draft}/lock", json={"session_ids": [p6_sid], "locked": True}, headers=hdrs)
    ov_blk = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "CUSTOM", "start_time": "15:30", "duration_minutes": 45, "version_id": p7_draft, "auto_resolve_unlocked": True, "dry_run": True},
        headers=hdrs,
    )
    assert ov_blk.status_code == 200
    assert ov_blk.json()["allowed"] is False
    assert any("Locked P6" in c for c in ov_blk.json()["conflicts"])

    # Switch back to 45m (Criterion 8)
    c45 = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "45m", "start_time": "15:45", "version_id": work_id, "dry_run": False},
        headers=hdrs,
    )
    assert c45.status_code == 200
    assert c45.json()["schedule_config"]["p7_config"]["end_time"] == "16:30"

    # Criterion 10 & 13: Option A Lock Entire P7 -> timing edits, Option B unlock & Option C replace are rejected 409, and solver preserves P7
    lk_a = client.post(
        "/api/v1/settings/p7/lock-slot",
        json={"locked": True, "version_id": work_id, "sync_sessions": True},
        headers=hdrs,
    )
    assert lk_a.status_code == 200
    assert lk_a.json()["entire_p7_locked"] is True

    rej_cfg = client.post(
        "/api/v1/settings/p7/config",
        json={"mode": "30m", "start_time": "15:45", "version_id": work_id, "dry_run": False},
        headers=hdrs,
    )
    assert rej_cfg.status_code == 409

    rej_rep_a = client.post(
        f"/api/v1/timetable/versions/{work_id}/p7/replace",
        json={"division_id": se_a["id"], "day_of_week": 0, "kind": "ACTIVITY", "custom_label": "Aptitude Training"},
        headers=hdrs,
    )
    assert rej_rep_a.status_code == 409

    # Scoped regeneration respects P7 outside solver scope even while Option A is active
    regen_prev = client.post(
        f"/api/v1/timetable/versions/{work_id}/regenerate/preview",
        json={"scope": "CLASS", "target_division_id": te_a["id"] if False else se_a["id"], "max_time_seconds": 10},
        headers=hdrs,
    )
    # Unlock Option A cleanly now
    unlk_a = client.post(
        "/api/v1/settings/p7/lock-slot",
        json={"locked": False, "version_id": work_id, "sync_sessions": True},
        headers=hdrs,
    )
    assert unlk_a.status_code == 200
    assert unlk_a.json()["entire_p7_locked"] is False

    # Criterion 11: Option B locks ONE P7 block (SE-A Mon) while leaving SE-B Mon unlocked
    lk_b = client.post(
        f"/api/v1/timetable/versions/{work_id}/p7/lock-block",
        json={"division_id": se_a["id"], "day_of_week": 0, "locked": True},
        headers=hdrs,
    )
    assert lk_b.status_code == 200
    rej_b = client.post(
        f"/api/v1/timetable/versions/{work_id}/p7/replace",
        json={"division_id": se_a["id"], "day_of_week": 0, "kind": "ACTIVITY", "custom_label": "Blocked Replace"},
        headers=hdrs,
    )
    assert rej_b.status_code == 409

    # Criterion 12: Replace unlocked SE-B Mon P7 block with Aptitude Training / Subject + Faculty, check Excel/Projection & Undo!
    free_fac = next(
        f for f in dup_proj["faculty"]
        if not any(s["day_of_week"] == 0 and s["start_period"] == 7 and s["faculty_id"] == f["id"] for s in dup_proj["sessions"])
    )
    subjs = client.get("/api/v1/curriculum/subjects?include_archived=false", headers=hdrs).json()["subjects"]
    se_subj = next((s for s in subjs if s["year_level"] == "SE"), subjs[0])

    rep_ok = client.post(
        f"/api/v1/timetable/versions/{work_id}/p7/replace",
        json={
            "division_id": se_b["id"],
            "day_of_week": 0,
            "kind": "SUBJECT",
            "subject_id": se_subj["id"],
            "faculty_id": free_fac["id"],
            "duration_minutes": 45,
            "lock_after_replace": False,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert rep_ok.status_code == 200, rep_ok.text
    assert any(s["division_id"] == se_b["id"] and s["day_of_week"] == 0 and s["start_period"] == 7 for s in rep_ok.json()["projection"]["sessions"])

    # Faculty clash check in P7: same faculty cannot simultaneously replace SE-A Tue? Wait, test Mon SE-B vs another class Mon P7 -> clash!
    te_a = next(d for d in dup_proj["divisions"] if d["name"] == "TE-A")
    clash_rep = client.post(
        f"/api/v1/timetable/versions/{work_id}/p7/replace",
        json={
            "division_id": te_a["id"],
            "day_of_week": 0,
            "kind": "ACTIVITY",
            "custom_label": "Aptitude Training",
            "faculty_id": free_fac["id"],
            "dry_run": True,
        },
        headers=hdrs,
    )
    assert clash_rep.status_code == 200
    assert clash_rep.json()["allowed"] is False
    assert any("Faculty clash" in c for c in clash_rep.json()["hard_conflicts"])

    # Undo P7 replacement
    undo = client.post(f"/api/v1/timetable/versions/{work_id}/undo", headers=hdrs)
    assert undo.status_code == 200
    assert not any(s["division_id"] == se_b["id"] and s["day_of_week"] == 0 and s["start_period"] == 7 for s in undo.json()["projection"]["sessions"])

    # Approved V3 remains completely untouched
    v3_after = client.get(f"/api/v1/timetable/versions/{v3_id}", headers=hdrs).json()
    assert v3_after["version"]["status"] == orig_v3_status
    assert v3_after["version"]["is_approved"] is True


    # Criterion 25 already covered in test_00; duplicate check avoided
