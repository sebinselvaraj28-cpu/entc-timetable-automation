"""API integration tests covering RBAC, loadsheet, corrections, editing, adaptive rescheduling & exports."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient

from app.core.database import engine
from app.main import app


@pytest.fixture(autouse=True)
def _preserve_db_around_api_integration():
    db_path = Path(__file__).resolve().parents[1] / "backend" / "timetable.db"
    bak_path = Path(__file__).resolve().parents[1] / "backend" / "backups" / "_pytest_api_restore_tmp.db"
    shutil.copy2(db_path, bak_path)
    yield
    app.dependency_overrides.clear()
    engine.dispose()
    if bak_path.exists():
        shutil.copy2(bak_path, db_path)
        bak_path.unlink(missing_ok=True)


def _login(client: TestClient, username: str, password: str) -> dict:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_api_workflow_rbac_rescheduling_and_exports():
    with TestClient(app) as client:
        admin_hdrs = _login(client, "admin", "admin123")

        # 1. Non-admin logins are strictly disabled cleanly while audit history stays preserved
        for non_admin_u, non_admin_p in [
            ("viewer", "viewer123"),
            ("coordinator", "coord123"),
            ("hod", "hod123"),
            ("vmj", "faculty123"),
        ]:
            r_dis = client.post("/api/v1/auth/login", json={"username": non_admin_u, "password": non_admin_p})
            assert r_dis.status_code == 403, f"Expected 403 for disabled role {non_admin_u}, got {r_dis.status_code}"

        # 2. Raw loadsheet immutability check (41 rows)
        r_raw = client.get("/api/v1/loadsheet/raw", headers=admin_hdrs)
        assert r_raw.status_code == 200
        raw_data = r_raw.json()
        assert len(raw_data["rows"]) == 41
        assert all(row["is_immutable"] for row in raw_data["rows"])

        # 3. Versions exist or generate one
        r_vers = client.get("/api/v1/timetable/versions", headers=admin_hdrs)
        assert r_vers.status_code == 200
        versions = r_vers.json()["versions"]
        if not versions:
            r_gen = client.post(
                "/api/v1/timetable/generate",
                json={"name": "API Baseline v1", "publish": True},
                headers=admin_hdrs,
            )
            assert r_gen.status_code == 200
            ver_id = r_gen.json()["version"]["id"]
        else:
            ver_id = versions[0]["id"]

        # 4. Excel & PDF exports
        r_xlsx = client.get(f"/api/v1/timetable/versions/{ver_id}/export/excel", headers=admin_hdrs)
        assert r_xlsx.status_code == 200
        assert r_xlsx.content[:2] == b"PK"  # valid zip/xlsx

        r_pdf = client.get(f"/api/v1/timetable/versions/{ver_id}/export/pdf", headers=admin_hdrs)
        assert r_pdf.status_code == 200
        assert r_pdf.content[:4] == b"%PDF"

        # 5. Room capacity edit
        r_rooms = client.get("/api/v1/rooms", headers=admin_hdrs)
        assert r_rooms.status_code == 200
        room_326 = next(r for r in r_rooms.json()["rooms"] if r["code"] == "326")
        r_patch_room = client.patch(f"/api/v1/rooms/{room_326['id']}", json={"capacity": 70}, headers=admin_hdrs)
        assert r_patch_room.status_code == 200
        assert r_patch_room.json()["capacity"] == 70
        # Restore null capacity so seed stays neutral
        client.patch(f"/api/v1/rooms/{room_326['id']}", json={"capacity": None}, headers=admin_hdrs)

        # 6. BE operational group create & delete
        r_grps = client.get("/api/v1/groups", headers=admin_hdrs)
        be_div = next(d for d in r_grps.json()["divisions"] if d["name"] == "BE")
        mc_subj = next(s for s in r_grps.json()["subjects"] if "Mobile Computing" in s["name"])
        r_new_grp = client.post(
            "/api/v1/groups",
            json={
                "division_id": be_div["id"],
                "subject_id": mc_subj["id"],
                "name": "BE-MC-G2",
                "group_type": "OPERATIONAL_GROUP",
                "student_count": 30,
                "is_provisional": True,
            },
            headers=admin_hdrs,
        )
        assert r_new_grp.status_code == 200
        new_gid = r_new_grp.json()["id"]
        r_del_grp = client.delete(f"/api/v1/groups/{new_gid}", headers=admin_hdrs)
        assert r_del_grp.status_code == 200

        # 7. Database backup
        r_bk = client.post("/api/v1/settings/backup", headers=admin_hdrs)
        assert r_bk.status_code == 200
        assert r_bk.json()["size_bytes"] > 0

        # 8. Manual edit conflict detection (moving a session onto same division/slot raises 409)
        r_detail = client.get(f"/api/v1/timetable/versions/{ver_id}", headers=admin_hdrs)
        assert r_detail.status_code == 200
        proj = r_detail.json()
        se_a_theories = [s for s in proj["sessions"] if s["division_name"] == "SE-A" and s["session_type"] == "THEORY"]
        assert len(se_a_theories) >= 2
        s1, s2 = se_a_theories[0], se_a_theories[1]
        r_clash = client.patch(
            f"/api/v1/timetable/sessions/{s2['id']}",
            json={"day_of_week": s1["day_of_week"], "start_period": s1["start_period"]},
            headers=admin_hdrs,
        )
        assert r_clash.status_code == 409

        # 9. Marathi attribution toggle and restore
        r_mar1 = client.post("/api/v1/loadsheet/marathi-attribution", json={"mode": "VMJ_ONLY"}, headers=admin_hdrs)
        assert r_mar1.status_code == 200
        assert r_mar1.json()["display_faculty_code"] == "VMJ"
        r_mar2 = client.post("/api/v1/loadsheet/marathi-attribution", json={"mode": "PROVISIONAL_BOTH"}, headers=admin_hdrs)
        assert r_mar2.status_code == 200
        assert r_mar2.json()["display_faculty_code"] == "VMJ / PG"

        # 10. Mid-semester requirement revision + incremental candidate generation + reject (restore clean state)
        reqs = client.get("/api/v1/loadsheet/requirements", headers=admin_hdrs).json()["requirements"]
        be_proj = next(r for r in reqs if r["division_name"] == "BE" and "Project" in r["subject_name"])
        orig_hrs = be_proj["weekly_hours"]
        r_chg = client.patch(
            f"/api/v1/timetable/requirements/{be_proj['id']}/hours",
            json={"weekly_hours": orig_hrs + 1, "reason": "Pytest adaptive rescheduling check", "reschedule_mode": "INCREMENTAL"},
            headers=admin_hdrs,
        )
        assert r_chg.status_code == 200
        cr_id = r_chg.json()["change_request_id"]
        r_rej = client.post(f"/api/v1/timetable/change-requests/{cr_id}/decision", json={"action": "REJECT", "reason": "Cleanup"}, headers=admin_hdrs)
        assert r_rej.status_code == 200
        # Restore original hours
        client.patch(
            f"/api/v1/timetable/requirements/{be_proj['id']}/hours",
            json={"weekly_hours": orig_hrs, "reason": "Restore", "reschedule_mode": "INCREMENTAL"},
            headers=admin_hdrs,
        )

