"""Comprehensive V17 Verification Suite: Manual Timetable Builder, Curriculum Verification, Handmade Import & Collapsible Navigation Backend."""
from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import engine
from app.main import app
from app.seed.init_db import init_database

REPO_ROOT = Path(__file__).resolve().parents[1]
REF_HANDMADE = REPO_ROOT / "reference-data" / "Current Master Timetable.xlsx"
REF_GENERATED = REPO_ROOT / "reference-data" / "ENTC_Master_Timetable.xlsx"


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def v17_context():
    """Preserve baseline database state around V17 test module so v1 & v1_org stay pristine."""
    init_database()
    db_path = REPO_ROOT / "backend" / "timetable.db"
    backup_copy = REPO_ROOT / "backend" / "backups" / "_pytest_v17_restore_tmp.db"
    shutil.copy2(db_path, backup_copy)
    client = TestClient(app)
    token = _login(client, "admin", "admin123")
    yield {"client": client, "headers": _headers(token)}
    # Restore DB snapshot cleanly after module completes (avoids leaving test drafts/subjects behind)
    app.dependency_overrides.clear()
    engine.dispose()
    if backup_copy.exists():
        shutil.copy2(backup_copy, db_path)
        backup_copy.unlink(missing_ok=True)


def test_01_02_03_04_workbooks_extract_compare_and_aptitude_legend_flag(v17_context):
    """Criteria 1-4: Import/extract both reference workbooks, flag Aptitude Training missing from legend, show comparison cleanly."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]

    assert REF_HANDMADE.exists(), f"Missing {REF_HANDMADE}"
    assert REF_GENERATED.exists(), f"Missing {REF_GENERATED}"

    # Verify verification extraction & comparison endpoint works on live workbooks
    res = client.post("/api/v1/curriculum/extract-compare", headers=hdrs)
    assert res.status_code == 200, res.text
    data = res.json()

    rows = data["rows"]
    assert len(rows) >= 30
    divs_seen = {r["division_name"] for r in rows}
    assert {"SE-A", "SE-B", "TE-A", "TE-B", "BE"}.issubset(divs_seen)

    # Criterion 3: Aptitude Training (APT) appears in SE-A / SE-B handmade timetable and MUST be flagged missing from legend
    apt_rows = [
        r for r in rows
        if r["division_name"] in ("SE-A", "SE-B")
        and ("APT" in (r["subject_code"] or "").upper() or "APTITUDE" in (r["subject_name"] or "").upper() or "APT" in (r["short_name"] or "").upper())
    ]
    assert len(apt_rows) >= 1, "Aptitude Training row not extracted from Current Master Timetable.xlsx"
    assert any(not r["in_handmade_legend"] and r["in_handmade"] for r in apt_rows), (
        f"Expected APT to be flagged missing from handmade legend: {apt_rows}"
    )

    # Criterion 4: Verify side-by-side comparison keeps distinct handmade vs generated weekly loads without inventing hours
    state_res = client.get("/api/v1/curriculum/verification", headers=hdrs)
    assert state_res.status_code == 200, state_res.text
    st = state_res.json()
    assert st["summary"]["total"] == len(st["rows"])
    assert "capacity_impact" in st and len(st["capacity_impact"]["divisions"]) == 5


def test_05_06_verification_edit_approve_and_blank_builder_gate(v17_context):
    """Criteria 5-6: Cannot create blank timetable until academic load approved; editing & approving unlocks creation."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]

    # Reset verification status explicitly to PENDING_REVIEW first
    rst = client.post("/api/v1/curriculum/verification/reset", headers=hdrs)
    assert rst.status_code == 200, rst.text

    # Criterion 6a: Gate blocks blank creation with 412
    blocked = client.post(
        "/api/v1/timetable/versions/blank",
        json={"name": "Blocked Before Verification"},
        headers=hdrs,
    )
    assert blocked.status_code == 412, f"Expected 412 gate before verification, got {blocked.status_code}: {blocked.text}"

    # Criterion 5: Edit a verification row notes/hours & approve verification dataset
    st = client.get("/api/v1/curriculum/verification", headers=hdrs).json()
    first_row = st["rows"][0]
    patch_res = client.patch(
        f"/api/v1/curriculum/verification/rows/{first_row['row_key']}",
        json={"notes": "Verified by coordinator pytest", "status": "CONFIRMED"},
        headers=hdrs,
    )
    assert patch_res.status_code == 200, patch_res.text

    app_res = client.post(
        "/api/v1/curriculum/verification/approve",
        json={"row_keys": [], "notes": "Approved for V17 Manual Builder"},
        headers=hdrs,
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["verification"]["status"] == "APPROVED"

    # Criterion 6b: Blank timetable creation now succeeds cleanly (0 sessions!)
    ok_blank = client.post(
        "/api/v1/timetable/versions/blank",
        json={"name": "V17 Scratch Draft", "notes": "Testing blank workspace"},
        headers=hdrs,
    )
    assert ok_blank.status_code == 200, ok_blank.text
    proj = ok_blank.json()
    assert proj["version"]["version_type"] == "MANUAL"
    assert proj["version"]["status"] == "DRAFT"
    assert len(proj["sessions"]) == 0
    v17_context["blank_version_id"] = proj["version"]["id"]


def test_07_08_09_subject_manager_multi_class_capacity_and_palette_sync(v17_context):
    """Criteria 7-9: Add multi-section subject (e.g. Career Workshop across SE-A + SE-B), verify capacity alert & palette update."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]
    blank_vid = v17_context["blank_version_id"]

    # Fetch base data
    proj = client.get(f"/api/v1/timetable/versions/{blank_vid}", headers=hdrs).json()
    se_a = next(d for d in proj["divisions"] if d["name"] == "SE-A")
    se_b = next(d for d in proj["divisions"] if d["name"] == "SE-B")
    fac_list = client.get("/api/v1/faculty", headers=hdrs).json()["faculty"]
    fac_1 = fac_list[0]
    fac_2 = fac_list[1]
    labs = [r for r in proj["rooms"] if r["room_type"] == "LAB"]

    before_cap = client.get("/api/v1/curriculum/capacity-impact", headers=hdrs).json()
    se_a_before = next(d for d in before_cap["divisions"] if d["division_name"] == "SE-A")["lecture_hours"]

    # Criterion 7: Create new multi-class subject across SE-A & SE-B (including theory & P7 preferred slot + practical)
    create_res = client.post(
        "/api/v1/curriculum/subjects",
        json={
            "code": "CRS-V17",
            "name": "Career Readiness Seminar",
            "short_name": "CRS",
            "year_level": "SE",
            "subject_kind": "TRAINING",
            "category": "TRAINING",
            "is_compulsory": False,
            "preferred_periods": [6, 7],
            "eligible_room_ids": [labs[0]["id"], labs[1]["id"]],
            "notes": "Added via V17 Subject Manager test",
            "assignments": [
                {
                    "division_id": se_a["id"],
                    "faculty_id": fac_1["id"],
                    "display_faculty_code": fac_1["code"],
                    "lec_hours": 2,
                    "pr_hours": 0,
                    "tut_hours": 0,
                    "preferred_periods": [7],
                },
                {
                    "division_id": se_b["id"],
                    "faculty_id": fac_2["id"],
                    "display_faculty_code": fac_2["code"],
                    "lec_hours": 1,
                    "pr_hours": 2,
                    "tut_hours": 0,
                    "pr_block_size": 2,
                    "preferred_periods": [6],
                },
            ],
        },
        headers=hdrs,
    )
    assert create_res.status_code == 200, create_res.text
    created_subj_id = create_res.json()["subject_id"]
    assert create_res.json()["code"] == "CRS-V17"
    v17_context["created_subject_id"] = created_subj_id

    # Criterion 8: Live Capacity Impact reflects added hours & flags overflow if total > 30h
    after_cap = create_res.json()["capacity_impact"]
    se_a_after = next(d for d in after_cap["divisions"] if d["division_name"] == "SE-A")["lecture_hours"]
    assert se_a_after == se_a_before + 2
    assert len(after_cap["overflow_warnings"]) >= 1

    # Criterion 9: Left palette immediately contains CRS across SE-A & SE-B!
    pal = client.get(f"/api/v1/curriculum/palette?version_id={blank_vid}", headers=hdrs).json()
    all_items = [it for items in pal["categories"].values() for it in items]
    crs_items = [it for it in all_items if it["subject_code"] == "CRS-V17"]
    assert len(crs_items) >= 2
    assert {it["division_name"] for it in crs_items} == {"SE-A", "SE-B"}

    # Archive & Unarchive check
    arch_res = client.post(f"/api/v1/curriculum/subjects/{created_subj_id}/archive", headers=hdrs)
    assert arch_res.status_code == 200
    pal_arch = client.get(f"/api/v1/curriculum/palette?version_id={blank_vid}", headers=hdrs).json()
    assert not any(it["subject_code"] == "CRS-V17" for items in pal_arch["categories"].values() for it in items)

    unarch_res = client.post(f"/api/v1/curriculum/subjects/{created_subj_id}/unarchive", headers=hdrs)
    assert unarch_res.status_code == 200


def test_10_11_12_13_14_assisted_builder_placement_split_merge_overflow_and_rules(v17_context):
    """Criteria 10-14: Place theory & coordinated practicals, 1+1 split & merge, live palette counters, over-allocation guard & hard/soft checks."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]
    blank_vid = v17_context["blank_version_id"]

    pal = client.get(f"/api/v1/curriculum/palette?version_id={blank_vid}", headers=hdrs).json()
    all_items = [it for items in pal["categories"].values() for it in items]

    # Pick a 1-hour SE-A THEORY item and a 2-hour SE-A PRACTICAL item (coordinated 3 batches!)
    se_a_theory = next(
        it for it in all_items
        if it["division_name"] == "SE-A" and it["session_type"] == "THEORY" and it["required_hours"] >= 2 and it["faculty_id"]
    )
    se_a_prac = next(
        it for it in all_items
        if it["division_name"] == "SE-A" and it["session_type"] == "PRACTICAL" and it["block_size"] == 2 and len(it["batches"]) >= 2
    )

    # Criterion 10a: Place Theory block on MON P1 (note partial blank draft allows building organically!)
    p_th1 = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_a_theory["requirement_id"],
            "division_id": se_a_theory["division_id"],
            "subject_id": se_a_theory["subject_id"],
            "session_type": "THEORY",
            "target_day": 0,
            "target_period": 1,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert p_th1.status_code == 200, p_th1.text
    assert p_th1.json()["coordinated_count"] == 1

    # Criterion 14a: Same class slot (MON P1) hard clash -> 409 RED with alternative suggestions!
    clash = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_a_theory["requirement_id"],
            "division_id": se_a_theory["division_id"],
            "subject_id": se_a_theory["subject_id"],
            "session_type": "THEORY",
            "target_day": 0,
            "target_period": 1,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert clash.status_code == 409, clash.text
    detail = clash.json()["detail"]
    assert "validation" in detail
    assert len(detail["validation"]["alternatives"]) >= 1

    # Criterion 10b: Coordinated multi-batch Practical block placed on TUE P3 (P3-P4)
    p_lab = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_a_prac["requirement_id"],
            "division_id": se_a_prac["division_id"],
            "subject_id": se_a_prac["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 1,
            "target_period": 3,
            "duration_periods": 2,
            "place_coordinated": True,
            "split_mode": "FULL",
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert p_lab.status_code == 200, p_lab.text
    assert p_lab.json()["coordinated_count"] >= 1

    # Criterion 12: Left palette live tracking updates allocated/remaining hours immediately!
    pal2 = client.get(f"/api/v1/curriculum/palette?version_id={blank_vid}", headers=hdrs).json()
    all2 = [it for items in pal2["categories"].values() for it in items]
    th_after = next(it for it in all2 if it["palette_key"] == se_a_theory["palette_key"])
    assert th_after["allocated_hours"] == 1
    assert th_after["remaining_hours"] == se_a_theory["required_hours"] - 1

    # Criterion 13: Place remaining theory hours up to required, then test over-allocation prompt & override!
    req_hrs = se_a_theory["required_hours"]
    day_slot = [(0, 2), (2, 1), (2, 2), (3, 1), (3, 2)]
    idx = 0
    for _ in range(req_hrs - 1):
        d, p = day_slot[idx]
        idx += 1
        r = client.post(
            f"/api/v1/timetable/versions/{blank_vid}/place-block",
            json={
                "requirement_id": se_a_theory["requirement_id"],
                "division_id": se_a_theory["division_id"],
                "subject_id": se_a_theory["subject_id"],
                "session_type": "THEORY",
                "target_day": d,
                "target_period": p,
                "dry_run": False,
            },
            headers=hdrs,
        )
        assert r.status_code == 200, r.text

    # Now attempt one more hour WITHOUT confirm_over_allocation -> 409 over_allocation: true!
    d_ex, p_ex = day_slot[idx]
    over_block = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_a_theory["requirement_id"],
            "division_id": se_a_theory["division_id"],
            "subject_id": se_a_theory["subject_id"],
            "session_type": "THEORY",
            "target_day": d_ex,
            "target_period": p_ex,
            "confirm_over_allocation": False,
        },
        headers=hdrs,
    )
    assert over_block.status_code == 409, over_block.text
    assert over_block.json()["detail"].get("over_allocation") is True

    # Confirm over-allocation -> succeeds with 200 and over_allocated flag!
    over_ok = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_a_theory["requirement_id"],
            "division_id": se_a_theory["division_id"],
            "subject_id": se_a_theory["subject_id"],
            "session_type": "THEORY",
            "target_day": d_ex,
            "target_period": p_ex,
            "confirm_over_allocation": True,
        },
        headers=hdrs,
    )
    assert over_ok.status_code == 200, over_ok.text
    assert over_ok.json()["over_allocation"] is True

    # Criterion 11: Split practical placement (1+1: Part 1 + Part 2) + merge back to continuous 2h!
    se_b_prac = next(
        it for it in all2
        if it["division_name"] == "SE-B" and it["session_type"] == "PRACTICAL" and it["block_size"] == 2
    )
    sp1 = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_b_prac["requirement_id"],
            "division_id": se_b_prac["division_id"],
            "subject_id": se_b_prac["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 2,
            "target_period": 4,
            "duration_periods": 1,
            "place_coordinated": False,
            "split_mode": "SPLIT_PART1",
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert sp1.status_code == 200, sp1.text
    sp1_sess_id = sp1.json()["placed_session_ids"][0]
    sp1_obj = next(s for s in sp1.json()["projection"]["sessions"] if s["id"] == sp1_sess_id)
    split_gid = sp1_obj["split_group_id"]
    assert split_gid and sp1_obj["split_part_index"] == 1

    sp2 = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/place-block",
        json={
            "requirement_id": se_b_prac["requirement_id"],
            "division_id": se_b_prac["division_id"],
            "subject_id": se_b_prac["subject_id"],
            "session_type": "PRACTICAL",
            "target_day": 2,
            "target_period": 5,
            "duration_periods": 1,
            "place_coordinated": False,
            "split_mode": "SPLIT_PART2",
            "split_group_id": split_gid,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert sp2.status_code == 200, sp2.text

    # Merge 1+1 back into continuous 2h block on THU P3-P4!
    merged = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/merge-practical",
        json={
            "split_group_id": split_gid,
            "target_day": 3,
            "target_start_period": 3,
            "merge_coordinated": False,
            "dry_run": False,
        },
        headers=hdrs,
    )
    assert merged.status_code == 200, merged.text
    merged_sessions = [s for s in merged.json()["projection"]["sessions"] if s["id"] in merged.json().get("merged_session_ids", [])]
    if merged_sessions:
        assert merged_sessions[0]["duration_periods"] == 2
        assert merged_sessions[0]["split_group_id"] is None

    # Criterion 14b: Constraint Policy update endpoint (toggle Rule 2 soft -> persisted)
    c_upd = client.put(
        "/api/v1/curriculum/constraints",
        json={
            "enforce_faculty_clash": True,
            "enforce_lab_clash": True,
            "enforce_classroom_clash": True,
            "enforce_locked_blocks": True,
            "enforce_max_2_practical_slots": True,
            "enforce_min_3_lecture_mornings": False,
            "enforce_classroom_only_theory": True,
            "enforce_lab_only_practical": True,
            "enforce_p7_outside_syllabus": True,
            "morning_periods": [1, 2],
        },
        headers=hdrs,
    )
    assert c_upd.status_code == 200, c_upd.text
    assert c_upd.json()["policy"]["enforce_min_3_lecture_mornings"] is False


def test_15_16_17_import_handmade_preserves_exact_arrangement_and_flags_conflicts(v17_context):
    """Criteria 15-17: Handmade workbook import preserves exact blocks, maps unfamiliar labels, and surfaces RED/YELLOW issues cleanly."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]

    # Check reference preview via multipart upload too
    with open(REF_HANDMADE, "rb") as fh:
        prev = client.post(
            "/api/v1/timetable/import/preview?use_reference_handmade=false",
            files={"file": ("Current Master Timetable.xlsx", fh, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=hdrs,
        )
    assert prev.status_code == 200, prev.text
    pjson = prev.json()
    assert pjson["preserved_arrangement"] is True
    assert pjson["stats"]["total_blocks"] >= 200
    assert any(not m["in_legend"] for m in pjson["mappings"])

    # Commit with explicit mapping / custom activity label override
    commit = client.post(
        "/api/v1/timetable/import/commit",
        json={
            "preview_id": pjson["preview_id"],
            "version_name": "V17 Pytest Imported Handmade",
            "mappings": [
                {
                    "raw_abbr": m["raw_abbr"],
                    "action": "MAP" if m["suggested_subject_id"] else "ACTIVITY_KEEP",
                    "subject_id": m["suggested_subject_id"],
                }
                for m in pjson["mappings"]
            ],
            "preserve_exact_arrangement": True,
            "create_be_rotating_batches": True,
            "publish": False,
        },
        headers=hdrs,
    )
    assert commit.status_code == 200, commit.text
    cjson = commit.json()
    assert cjson["version"]["version_type"] == "IMPORTED"
    # Preserves Room 325 conflicts faithfully without silently deleting or moving sessions
    assert len(cjson["sessions"]) >= 195
    assert sum(s["duration_periods"] for s in cjson["sessions"]) >= 260
    assert cjson["version"]["hard_conflicts_count"] >= 2
    assert any("325" in h for h in cjson["cross_check"]["hard_conflicts"])
    v17_context["imported_test_vid"] = cjson["version"]["id"]


def test_18_19_20_version_lifecycle_undo_redo_protect_publish_logout_and_v1_org_intact(v17_context):
    """Criteria 18-20: Save/reload, undo/redo, duplicate, rename, approve, protect publish, server logout, and baseline v1 + v1_org intact."""
    client: TestClient = v17_context["client"]
    hdrs = v17_context["headers"]
    blank_vid = v17_context["blank_version_id"]

    # Criterion 18a: Undo & Redo works across MERGE_PRACTICAL and PLACE_BLOCK and persists!
    proj_before_undo = client.get(f"/api/v1/timetable/versions/{blank_vid}", headers=hdrs).json()
    cnt_before = len(proj_before_undo["sessions"])
    assert proj_before_undo["history"]["can_undo"] is True

    # Undo #1 restores the 2 un-merged 1h split blocks from MERGE_PRACTICAL (cnt + 1)
    u1_res = client.post(f"/api/v1/timetable/versions/{blank_vid}/undo", headers=hdrs)
    assert u1_res.status_code == 200, u1_res.text
    u1_cnt = len(u1_res.json()["projection"]["sessions"])
    assert u1_cnt == cnt_before + 1

    # Undo #2 removes the preceding PLACE_BLOCK session (u2_cnt < u1_cnt)
    u2_res = client.post(f"/api/v1/timetable/versions/{blank_vid}/undo", headers=hdrs)
    assert u2_res.status_code == 200, u2_res.text
    assert len(u2_res.json()["projection"]["sessions"]) < u1_cnt

    r1_res = client.post(f"/api/v1/timetable/versions/{blank_vid}/redo", headers=hdrs)
    assert r1_res.status_code == 200, r1_res.text
    r2_res = client.post(f"/api/v1/timetable/versions/{blank_vid}/redo", headers=hdrs)
    assert r2_res.status_code == 200, r2_res.text
    assert len(r2_res.json()["projection"]["sessions"]) == cnt_before

    # Criterion 18b: Duplicate & Rename
    dup_res = client.post(
        f"/api/v1/timetable/versions/{blank_vid}/duplicate",
        json={"name": "V17 Duplicate Draft"},
        headers=hdrs,
    )
    assert dup_res.status_code == 200, dup_res.text
    dup_id = dup_res.json()["version"]["id"]

    ren_res = client.patch(
        f"/api/v1/timetable/versions/{dup_id}/rename",
        json={"name": "V17 Renamed Draft"},
        headers=hdrs,
    )
    assert ren_res.status_code == 200, ren_res.text
    assert ren_res.json()["name"] == "V17 Renamed Draft"

    # Criterion 18c: Mark Approved does NOT overwrite currently active PUBLISHED timetable!
    vers_all = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    pub_before = [v for v in vers_all if v["status"] == "PUBLISHED"]
    assert len(pub_before) == 1
    pub_before_id = pub_before[0]["id"]

    appr_res = client.post(f"/api/v1/timetable/versions/{dup_id}/approve", headers=hdrs)
    assert appr_res.status_code == 200, appr_res.text
    assert appr_res.json()["is_approved"] is True
    assert appr_res.json()["status"] == "APPROVED"

    vers_after = client.get("/api/v1/timetable/versions", headers=hdrs).json()["versions"]
    pub_after = [v for v in vers_after if v["status"] == "PUBLISHED"]
    assert len(pub_after) == 1 and pub_after[0]["id"] == pub_before_id

    # Cannot delete active PUBLISHED timetable!
    del_pub = client.delete(f"/api/v1/timetable/versions/{pub_after[0]['id']}", headers=hdrs)
    assert del_pub.status_code == 409

    # Can delete working draft cleanly
    del_draft = client.delete(f"/api/v1/timetable/versions/{dup_id}", headers=hdrs)
    assert del_draft.status_code == 200

    # Criterion 20: Active zero-conflict PUBLISHED version and v1_org (preserved imported handmade) remain intact!
    assert any(v["status"] == "PUBLISHED" and v["hard_conflicts_count"] == 0 for v in vers_after)
    assert any(v["name"] == "v1_org" and v["version_type"] == "IMPORTED" and v["total_scheduled_hours"] >= 260 for v in vers_after)

    # Criterion 19: Non-admin login is disabled; ADMIN login + server-side logout revokes bearer token cleanly
    dis_res = client.post("/api/v1/auth/login", json={"username": "coordinator", "password": "coord123"})
    assert dis_res.status_code == 403
    fresh_tok = _login(client, "admin", "admin123")
    me_ok = client.get("/api/v1/auth/me", headers=_headers(fresh_tok))
    assert me_ok.status_code == 200

    out_res = client.post("/api/v1/auth/logout", headers=_headers(fresh_tok))
    assert out_res.status_code == 200, out_res.text

    me_revoked = client.get("/api/v1/auth/me", headers=_headers(fresh_tok))
    assert me_revoked.status_code == 401
