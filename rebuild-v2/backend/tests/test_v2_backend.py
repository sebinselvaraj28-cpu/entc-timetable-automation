"""Comprehensive backend tests for ENTC Timetable Automation V2."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Configure isolated test environment before importing app modules
_tmp_dir = tempfile.mkdtemp(prefix="entc_v2_test_")
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmp_dir) / 'test_v2.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long-12345"
os.environ["INITIAL_ADMIN_PASSWORD"] = "TestAdmin@2026"

from app.core.database import Base, get_db  # noqa: E402
from app.core.security import login_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed_service import seed_initial_data  # noqa: E402

_test_engine = create_engine(
    os.environ["DATABASE_URL"],
    connect_args={"check_same_thread": False},
    future=True,
)
TestingSessionLocal = sessionmaker(bind=_test_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=_test_engine)
    db = TestingSessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_test_engine)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _login_headers(client: TestClient) -> dict[str, str]:
    login_rate_limiter.reset("testclient:admin")
    res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "TestAdmin@2026"})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_endpoint(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_auth_login_refresh_and_logout_revocation(client: TestClient):
    login_rate_limiter.reset("testclient:admin")
    res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "TestAdmin@2026"})
    assert res.status_code == 200
    data = res.json()
    access = data["access_token"]
    refresh = data["refresh_token"]

    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me_res.status_code == 200
    assert me_res.json()["username"] == "admin"

    # Refresh rotates token
    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref_res.status_code == 200
    # Reusing old refresh token must fail
    ref_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert ref_reuse.status_code == 401

    # Logout revokes access token in DB
    out_res = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {access}"})
    assert out_res.status_code == 200
    after_logout = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert after_logout.status_code == 401


def test_login_rate_limiting(client: TestClient):
    login_rate_limiter.reset("testclient:ratelimit_user")
    for _ in range(10):
        r = client.post("/api/v1/auth/login", json={"username": "ratelimit_user", "password": "wrong"})
        assert r.status_code == 401
    blocked = client.post("/api/v1/auth/login", json={"username": "ratelimit_user", "password": "wrong"})
    assert blocked.status_code == 429


def test_setup_divisions_and_none_external_faculty(client: TestClient):
    headers = _login_headers(client)
    divs = client.get("/api/v1/setup/divisions", headers=headers).json()
    assert {d["name"] for d in divs} == {"SE-A", "SE-B", "TE-A", "TE-B", "BE"}

    facs = client.get("/api/v1/setup/faculty", headers=headers).json()
    none_fac = next(f for f in facs if f["code"] == "NONE")
    assert none_fac["is_external"] is True
    assert none_fac["assigned_weekly_hours"] == 0

    # External NONE faculty cannot hold departmental availability constraints
    c_res = client.post(
        f"/api/v1/setup/faculty/{none_fac['id']}/commitments",
        headers=headers,
        json={"commitment_type": "UNAVAILABLE_DAY", "day_of_week": 0},
    )
    assert c_res.status_code == 400


def test_blank_manual_builder_and_lock_protection(client: TestClient):
    headers = _login_headers(client)
    terms = client.get("/api/v1/setup/terms", headers=headers).json()
    term_id = terms[0]["id"]
    divs = client.get(f"/api/v1/setup/divisions?term_id={term_id}", headers=headers).json()
    rooms = client.get("/api/v1/setup/rooms", headers=headers).json()
    subjs = client.get("/api/v1/setup/subjects", headers=headers).json()

    # Blank version starts with 0 sessions
    blank_res = client.post(
        "/api/v1/timetable/versions/blank",
        headers=headers,
        json={"term_id": term_id, "name": "Manual Blank V2"},
    )
    assert blank_res.status_code == 201
    ver = blank_res.json()
    assert ver["is_blank"] is True
    assert ver["session_count"] == 0

    # Add a classroom-based practical (explicitly allowed without warnings)
    classroom = next(r for r in rooms if r["room_type"] == "CLASSROOM")
    add_res = client.post(
        f"/api/v1/timetable/versions/{ver['id']}/sessions",
        headers=headers,
        json={
            "division_id": divs[0]["id"],
            "subject_id": subjs[0]["id"],
            "room_id": classroom["id"],
            "day_of_week": 0,
            "start_period": 1,
            "duration_periods": 2,
            "session_type": "PRACTICAL",
            "is_locked": True,
        },
    )
    assert add_res.status_code == 201
    sess = add_res.json()

    # Locked session cannot be moved or deleted
    move_res = client.patch(
        f"/api/v1/timetable/versions/{ver['id']}/sessions/{sess['id']}",
        headers=headers,
        json={"day_of_week": 1},
    )
    assert move_res.status_code == 400
    del_res = client.delete(
        f"/api/v1/timetable/versions/{ver['id']}/sessions/{sess['id']}",
        headers=headers,
    )
    assert del_res.status_code == 400

    # Unlock, then split 2-period practical into 1+1
    unlock_res = client.patch(
        f"/api/v1/timetable/versions/{ver['id']}/sessions/{sess['id']}",
        headers=headers,
        json={"is_locked": False},
    )
    assert unlock_res.status_code == 200
    split_res = client.post(
        f"/api/v1/timetable/versions/{ver['id']}/sessions/{sess['id']}/split",
        headers=headers,
    )
    assert split_res.status_code == 200
    parts = split_res.json()
    assert len(parts) == 2
    assert parts[0]["duration_periods"] == 1 and parts[1]["duration_periods"] == 1
    assert parts[0]["split_group_id"] == parts[1]["split_group_id"]


def test_auto_generation_heatmaps_and_lifecycle(client: TestClient):
    headers = _login_headers(client)
    terms = client.get("/api/v1/setup/terms", headers=headers).json()
    term_id = terms[0]["id"]

    gen_res = client.post(
        "/api/v1/timetable/generate",
        headers=headers,
        json={"term_id": term_id, "name": "Auto Draft V2", "max_time_seconds": 15.0},
    )
    assert gen_res.status_code == 200, gen_res.text
    payload = gen_res.json()
    ver_id = payload["version"]["id"]
    assert payload["stats"]["feasible"] is True
    assert payload["stats"]["scheduled_count"] > 0

    # Validation must report 0 hard conflicts
    val_res = client.get(f"/api/v1/timetable/versions/{ver_id}/validate", headers=headers)
    assert val_res.status_code == 200
    assert val_res.json()["is_valid"] is True
    assert val_res.json()["hard_conflicts"] == []

    # Separate classroom and lab heatmaps
    cls_hm = client.get(f"/api/v1/timetable/versions/{ver_id}/heatmaps/classrooms", headers=headers).json()
    lab_hm = client.get(f"/api/v1/timetable/versions/{ver_id}/heatmaps/labs", headers=headers).json()
    assert len(cls_hm) == 5
    assert all(r["room_type"] == "CLASSROOM" for r in cls_hm)
    assert len(lab_hm) == 7
    assert all(r["room_type"] == "LAB" for r in lab_hm)

    # Publish requires explicit confirmation
    pub_no_confirm = client.patch(
        f"/api/v1/timetable/versions/{ver_id}/status",
        headers=headers,
        json={"status": "PUBLISHED", "confirm_publish": False},
    )
    assert pub_no_confirm.status_code == 400

    pub_ok = client.patch(
        f"/api/v1/timetable/versions/{ver_id}/status",
        headers=headers,
        json={"status": "PUBLISHED", "confirm_publish": True},
    )
    assert pub_ok.status_code == 200
    assert pub_ok.json()["status"] == "PUBLISHED"

    # Restore creates a new DRAFT without overwriting published
    rest_res = client.post(f"/api/v1/timetable/versions/{ver_id}/restore", headers=headers)
    assert rest_res.status_code == 201
    assert rest_res.json()["status"] == "DRAFT"
    assert rest_res.json()["parent_version_id"] == ver_id
