"""Verification Suite for V16 UI Restoration, Export Separation, Classroom vs Lab Heatmaps, Lifecycle & Admin-Only Auth."""
from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import engine
from app.main import app
from app.seed.init_db import init_database


@pytest.fixture(scope="module")
def restore_ctx():
    init_database()
    db_path = BACKEND_DIR / "timetable.db"
    bak_path = BACKEND_DIR / "backups" / "_pytest_major_restore_tmp.db"
    shutil.copy2(db_path, bak_path)
    client = TestClient(app)
    res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    hdrs = {"Authorization": f"Bearer {res.json()['access_token']}"}
    yield {"client": client, "headers": hdrs}
    app.dependency_overrides.clear()
    engine.dispose()
    if bak_path.exists():
        shutil.copy2(bak_path, db_path)
        bak_path.unlink(missing_ok=True)


def _open_ws_text(content: bytes, sheet_name: str | None = None) -> tuple[openpyxl.worksheet.worksheet.Worksheet, str]:
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb[sheet_name] if sheet_name else wb.active
    txt = " ".join(
        str(ws.cell(r, c).value)
        for r in range(1, ws.max_row + 1)
        for c in range(1, ws.max_column + 1)
        if ws.cell(r, c).value is not None
    )
    return ws, txt


def test_part1_part2_part8_part10_ui_export_separation_and_branding():
    """Parts 1, 2, 8, 10: V16 website styling restored cleanly, zero print footers on site, branding icon/logo & zero Class-wise Distribution."""
    tg_src = (REPO_ROOT / "frontend" / "src" / "components" / "TimetableGrid.tsx").read_text(encoding="utf-8")
    page_src = (REPO_ROOT / "frontend" / "src" / "app" / "page.tsx").read_text(encoding="utf-8")
    exp_src = (BACKEND_DIR / "app" / "services" / "exporter.py").read_text(encoding="utf-8")

    # V16 website styling restored; no print styling or footer tables inside website grid
    assert "#1E3A5F" in tg_src
    assert "Times New Roman" not in tg_src
    assert "Name of Subject" not in tg_src
    assert "Name of faculty" not in tg_src
    assert "Time Table In Charge" not in tg_src
    assert "Dean Academics" not in tg_src

    # Master view contains zero Class-wise Distribution section
    assert "Class-wise Distribution" not in page_src

    # Official Excel print presentation retains Times New Roman + Trinity logo
    assert "Times New Roman" in exp_src
    assert "trinity-logo_.png" in exp_src
    assert (REPO_ROOT / "frontend" / "public" / "trinity-logo.png").exists()
    assert (REPO_ROOT / "frontend" / "src" / "app" / "icon.png").exists()

    # Login screen displays Trinity logo cleanly and omits Quick-Fill/non-admin buttons & default password
    assert "/trinity-logo.png" in page_src
    assert "Role Quick-Fill" not in page_src
    assert 'useState("admin123")' not in page_src


def test_part3_optional_export_checkboxes_preferences_and_preview(restore_ctx):
    """Part 3: Optional footer section checkboxes toggle independently with zero blank boxes, saved preferences, and preview API."""
    client: TestClient = restore_ctx["client"]
    hdrs = restore_ctx["headers"]

    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v3 = next((v for v in vers if v["version_number"] == 3), vers[0])
    proj = client.get(f"/api/v1/timetable/versions/{v3['id']}", headers=hdrs).json()
    te_b = next(d for d in proj["divisions"] if d["name"] == "TE-B")

    # 1. Preferences GET & PUT persistence
    put_pref = client.put(
        "/api/v1/settings/export-preferences",
        json={
            "include_subject_legend": True,
            "include_faculty_legend": False,
            "include_faculty_summary": False,
            "include_tt_incharge_sig": True,
            "include_hod_sig": False,
            "include_dean_sig": False,
        },
        headers=hdrs,
    )
    assert put_pref.status_code == 200
    assert put_pref.json()["include_faculty_legend"] is False
    assert client.get("/api/v1/settings/export-preferences", headers=hdrs).json()["include_tt_incharge_sig"] is True

    # 2. Preview API reflects exact enabled vs omitted options
    prev = client.get(
        f"/api/v1/timetable/versions/{v3['id']}/export/preview?category=DIVISION&target_id={te_b['id']}",
        headers=hdrs,
    )
    assert prev.status_code == 200
    pv = prev.json()
    assert len(pv["subject_legend"]) > 0
    assert pv["faculty_legend"] == []
    assert pv["faculty_summary"] == []
    assert [s["title"] for s in pv["signatures"]] == ["Time Table In Charge"]

    # 3. Actual downloaded Excel matches preview & removes blank rows/tables when sections unchecked
    dl_partial = client.get(
        f"/api/v1/timetable/versions/{v3['id']}/export/division/{te_b['id']}",
        headers=hdrs,
    )
    assert dl_partial.status_code == 200
    ws_part, txt_part = _open_ws_text(dl_partial.content, "TE-B")
    assert len(getattr(ws_part, "_images", [])) >= 1
    assert "Name of Subject" in txt_part
    assert "Name of faculty" not in txt_part
    assert "Time Table In Charge" in txt_part
    assert "HOD (E&TC)" not in txt_part
    assert "Dean Academics" not in txt_part

    # 4. ALL checkboxes False -> no legend tables, no summary rows, no signature rows, compact grid print_area!
    dl_none = client.get(
        f"/api/v1/timetable/versions/{v3['id']}/export/division/{te_b['id']}"
        "?include_subject_legend=false&include_faculty_legend=false&include_faculty_summary=false"
        "&include_tt_incharge_sig=false&include_hod_sig=false&include_dean_sig=false",
        headers=hdrs,
    )
    assert dl_none.status_code == 200
    ws_none, txt_none = _open_ws_text(dl_none.content, "TE-B")
    assert "Name of Subject" not in txt_none
    assert "Name of faculty" not in txt_none
    assert "Time Table In Charge" not in txt_none
    assert ws_none.max_row == 11  # Header (1..6) + 5 weekdays (7..11) ONLY!


def test_part4_part5_separate_classroom_vs_lab_and_no_suitability_restrictions(restore_ctx):
    """Parts 4 & 5: Classroom Utilization strictly separates classrooms from Lab Utilization; suitability preferences removed."""
    client: TestClient = restore_ctx["client"]
    hdrs = restore_ctx["headers"]

    vers = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    v3 = next((v for v in vers if v["version_number"] == 3), vers[0])
    proj = client.get(f"/api/v1/timetable/versions/{v3['id']}", headers=hdrs).json()

    ru = proj["occupancy"]["room_utilization"]
    lu = proj["occupancy"]["lab_utilization"]
    assert ru["classroom_count"] == 5
    assert ru["lab_count"] == 0
    assert all(r["room_type"] == "CLASSROOM" for r in ru["rooms"])
    assert len(lu["labs"]) == 7

    rooms_resp = client.get("/api/v1/rooms", headers=hdrs).json()
    assert len(rooms_resp["rooms"]) == 12
    assert rooms_resp["preferences"] == []


def test_part6_part7_part9_blank_start_pipeline_lifecycle_and_admin_only(restore_ctx):
    """Parts 6, 7, 9: Blank Build From Scratch = 0 sessions; Draft -> Pipeline -> Resume -> Publish conflict guard -> Rollback; Admin-only auth."""
    client: TestClient = restore_ctx["client"]
    hdrs = restore_ctx["headers"]

    # Non-admin login accounts blocked cleanly while audit logs stay intact
    for uname, pwd in [("coordinator", "coord123"), ("hod", "hod123"), ("vmj", "faculty123"), ("viewer", "viewer123")]:
        assert client.post("/api/v1/auth/login", json={"username": uname, "password": pwd}).status_code == 403
    audit_res = client.get("/api/v1/audit?limit=50", headers=hdrs).json()
    assert len(audit_res["logs"]) > 0

    # Approve curriculum if needed, then create blank draft (must start completely empty!)
    client.post("/api/v1/curriculum/verification/approve", json={"row_keys": [], "notes": "test"}, headers=hdrs)
    blank = client.post(
        "/api/v1/timetable/versions/blank",
        json={"name": "Zero Session Scratch", "notes": "Lifecycle test"},
        headers=hdrs,
    )
    assert blank.status_code == 200, blank.text
    bproj = blank.json()
    bid = bproj["version"]["id"]
    assert len(bproj["sessions"]) == 0
    assert bproj["version"]["status"] == "DRAFT"

    # Save Draft -> Move to Pipeline -> Resume Editing -> Publish blocked by unscheduled/conflicts if any, then cleanup
    r_sd = client.post(f"/api/v1/timetable/versions/{bid}/save-draft", json={}, headers=hdrs)
    assert r_sd.status_code == 200 and r_sd.json()["version"]["status"] == "DRAFT"

    r_pipe = client.post(f"/api/v1/timetable/versions/{bid}/move-to-pipeline", headers=hdrs)
    assert r_pipe.status_code == 200 and r_pipe.json()["version"]["status"] == "PIPELINE"

    r_res = client.post(f"/api/v1/timetable/versions/{bid}/resume-draft", headers=hdrs)
    assert r_res.status_code == 200 and r_res.json()["version"]["status"] == "DRAFT"

    # Empty 0-session draft has missing required hours (unscheduled hard conflicts) -> publish MUST reject with 409!
    r_pub_fail = client.post(f"/api/v1/timetable/versions/{bid}/publish", json={"confirm": True}, headers=hdrs)
    assert r_pub_fail.status_code == 409

    # Valid consolidated version (v3) can promote cleanly via Pipeline -> Publish without losing prior version history
    v3_id = next(v["id"] for v in client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"] if v["version_number"] == 3)
    dup = client.post(f"/api/v1/timetable/versions/{v3_id}/duplicate", json={"name": "Lifecycle Candidate"}, headers=hdrs).json()
    did = dup["version"]["id"]
    assert client.post(f"/api/v1/timetable/versions/{did}/move-to-pipeline", headers=hdrs).json()["version"]["status"] == "PIPELINE"
    pub_ok = client.post(f"/api/v1/timetable/versions/{did}/publish", json={"confirm": True, "notes": "verified"}, headers=hdrs)
    assert pub_ok.status_code == 200, pub_ok.text
    assert pub_ok.json()["status"] == "PUBLISHED"

    # Cleanup blank draft cleanly (active published restore is handled cleanly by fixture)
    assert client.delete(f"/api/v1/timetable/versions/{bid}", headers=hdrs).status_code == 200
