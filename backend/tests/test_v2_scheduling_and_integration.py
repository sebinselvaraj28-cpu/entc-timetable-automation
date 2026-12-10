"""Scheduling constraint, PostgreSQL compatibility, and end-to-end workflow integration tests."""
from __future__ import annotations

import io
import os
import tempfile
from collections import defaultdict
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, schema
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker

_tmp_dir = tempfile.mkdtemp(prefix="entc_v2_integ_test_")
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmp_dir) / 'integ_v2.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long-12345"
os.environ["INITIAL_ADMIN_PASSWORD"] = "TestAdmin@2026"

from app.core.database import Base, get_db, resolve_database_url  # noqa: E402
from app.core.security import login_rate_limiter  # noqa: E402
from app.engine.contracts import (  # noqa: E402
    EngineConfig,
    EngineDivision,
    EngineFaculty,
    EngineInput,
    EngineLoadItem,
    EngineRoom,
    EngineSessionSnapshot,
)
from app.engine.solver import solve_timetable  # noqa: E402
from app.engine.validator import validate_sessions  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed_service import seed_initial_data  # noqa: E402

_engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False}, future=True)
SessionTest = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _override_db():
    db = SessionTest()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def init_integ_db():
    Base.metadata.create_all(bind=_engine)
    db = SessionTest()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    app.dependency_overrides[get_db] = _override_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_engine)


def test_postgresql_url_normalization_and_ddl_compilation():
    assert resolve_database_url("postgres://u:p@ep-cool.neon.tech/db") == "postgresql+psycopg2://u:p@ep-cool.neon.tech/db"
    assert resolve_database_url("postgresql://u:p@ep-cool.neon.tech/db") == "postgresql+psycopg2://u:p@ep-cool.neon.tech/db"
    pg_dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(schema.CreateTable(table).compile(dialect=pg_dialect))
        assert f"CREATE TABLE {table.name}" in ddl


def test_solver_constraints_none_faculty_and_locked_sessions():
    rooms = [
        EngineRoom(id=1, code="326", room_type="CLASSROOM"),
        EngineRoom(id=2, code="325", room_type="CLASSROOM"),
        EngineRoom(id=3, code="202", room_type="LAB"),
        EngineRoom(id=4, code="204", room_type="LAB"),
    ]
    divs = [
        EngineDivision(id=1, name="SE-A", home_room_id=1, batch_ids=[11, 12]),
        EngineDivision(id=2, name="SE-B", home_room_id=2, batch_ids=[21, 22]),
    ]
    facs = [
        EngineFaculty(id=1, code="NONE", is_external=True),
        EngineFaculty(id=2, code="DDK", is_external=False),
        EngineFaculty(id=3, code="KDP", is_external=False),
    ]
    loads = [
        # Simultaneous NONE external training on both divisions allowed
        EngineLoadItem(load_id=1, division_id=1, subject_id=1, subject_short_name="APT", faculty_id=1, faculty_code="NONE", faculty_is_external=True, session_type="TRAINING", weekly_hours=2, block_size=1),
        EngineLoadItem(load_id=2, division_id=2, subject_id=1, subject_short_name="APT", faculty_id=1, faculty_code="NONE", faculty_is_external=True, session_type="TRAINING", weekly_hours=2, block_size=1),
        EngineLoadItem(load_id=3, division_id=1, subject_id=2, subject_short_name="S&S", faculty_id=2, faculty_code="DDK", faculty_is_external=False, session_type="THEORY", weekly_hours=4, block_size=1),
        EngineLoadItem(load_id=4, division_id=1, subject_id=3, subject_short_name="AC", faculty_id=3, faculty_code="KDP", faculty_is_external=False, session_type="THEORY", weekly_hours=3, block_size=1),
        EngineLoadItem(load_id=5, division_id=1, subject_id=3, subject_short_name="AC", faculty_id=3, faculty_code="KDP", faculty_is_external=False, session_type="PRACTICAL", weekly_hours=2, block_size=2, group_ids=[11, 12]),
    ]
    locked = [
        EngineSessionSnapshot(
            load_id=3, division_id=1, subject_id=2, subject_short_name="S&S",
            faculty_id=2, faculty_code="DDK", faculty_is_external=False,
            room_id=1, room_code="326", day_of_week=0, start_period=1,
            duration_periods=1, session_type="THEORY", is_locked=True,
        )
    ]

    out = solve_timetable(EngineInput(divisions=divs, rooms=rooms, faculty=facs, loads=loads, locked_sessions=locked, config=EngineConfig(max_time_seconds=15.0)))
    assert out.feasible is True
    assert out.unscheduled == []
    # Locked session preserved
    assert any(s.is_locked and s.day_of_week == 0 and s.start_period == 1 for s in out.sessions)

    # Validate zero hard conflicts & max 2 practicals/day & >=3 lecture mornings
    hard, _ = validate_sessions(out.sessions, divs, rooms)
    assert hard == []
    prac_by_div_day = defaultdict(set)
    for s in out.sessions:
        if s.session_type == "PRACTICAL":
            for off in range(s.duration_periods):
                prac_by_div_day[(s.division_id, s.day_of_week)].add(s.start_period + off)
    assert all(len(ps) <= 2 for ps in prac_by_div_day.values())

    # Verify classroom-based practical triggers zero warnings
    classroom_prac = [
        EngineSessionSnapshot(
            division_id=1, subject_id=3, subject_short_name="AC",
            faculty_id=3, faculty_code="KDP", faculty_is_external=False,
            room_id=1, room_code="326", practical_group_id=11,
            day_of_week=2, start_period=5, duration_periods=2, session_type="PRACTICAL",
        )
    ]
    h2, w2 = validate_sessions(classroom_prac, divs, rooms)
    assert h2 == [] and w2 == []


def test_full_end_to_end_workflow_integration():
    with TestClient(app) as c:
        login_rate_limiter.reset("testclient:admin")
        login_res = c.post("/api/v1/auth/login", json={"username": "admin", "password": "TestAdmin@2026"})
        assert login_res.status_code == 200
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        # 1. Create custom term, division, batch, room, faculty, subject, load
        term = c.post("/api/v1/setup/terms", headers=headers, json={"name": "Integration Term", "is_active": False}).json()
        room = c.post("/api/v1/setup/rooms", headers=headers, json={"code": "401", "name": "Room 401", "room_type": "CLASSROOM"}).json()
        lab = c.post("/api/v1/setup/rooms", headers=headers, json={"code": "402L", "name": "Lab 402", "room_type": "LAB"}).json()
        div = c.post("/api/v1/setup/divisions", headers=headers, json={"term_id": term["id"], "name": "SE-INT", "year_level": "SE", "home_room_id": room["id"]}).json()
        batch = c.post("/api/v1/setup/batches", headers=headers, json={"division_id": div["id"], "name": "I1", "group_type": "FIXED_BATCH"}).json()
        fac = c.post("/api/v1/setup/faculty", headers=headers, json={"code": "INTF", "full_name": "Prof. Integration"}).json()
        subj = c.post("/api/v1/setup/subjects", headers=headers, json={"code": "INT-101", "name": "Integration Systems", "short_name": "INTS"}).json()
        c.post(
            "/api/v1/setup/loads",
            headers=headers,
            json={"term_id": term["id"], "division_id": div["id"], "subject_id": subj["id"], "faculty_id": fac["id"], "session_type": "THEORY", "weekly_hours": 2, "block_size": 1},
        )
        c.post(
            "/api/v1/setup/loads",
            headers=headers,
            json={"term_id": term["id"], "division_id": div["id"], "subject_id": subj["id"], "faculty_id": fac["id"], "session_type": "PRACTICAL", "weekly_hours": 2, "block_size": 2, "group_ids": [batch["id"]]},
        )

        # 2. Verify academic loads
        verify_res = c.get(f"/api/v1/setup/loads/verify?term_id={term['id']}", headers=headers)
        assert verify_res.status_code == 200
        assert verify_res.json()["total_required_hours"] == 4

        # 3. Create blank timetable -> 0 sessions
        blank = c.post("/api/v1/timetable/versions/blank", headers=headers, json={"term_id": term["id"], "name": "Blank Int"}).json()
        assert blank["session_count"] == 0

        # 4. Add manual session
        add_s = c.post(
            f"/api/v1/timetable/versions/{blank['id']}/sessions",
            headers=headers,
            json={"division_id": div["id"], "subject_id": subj["id"], "faculty_id": fac["id"], "room_id": lab["id"], "practical_group_id": batch["id"], "day_of_week": 0, "start_period": 1, "duration_periods": 2, "session_type": "PRACTICAL"},
        )
        assert add_s.status_code == 201

        # 5. Generate another timetable automatically
        gen = c.post("/api/v1/timetable/generate", headers=headers, json={"term_id": term["id"], "name": "Auto Int", "max_time_seconds": 15.0}).json()
        auto_vid = gen["version"]["id"]
        assert gen["stats"]["feasible"] is True
        assert gen["stats"]["scheduled_count"] == 3  # 2h theory (2x1h) + 2h practical (1x2h)

        # 6. Validate it
        val = c.get(f"/api/v1/timetable/versions/{auto_vid}/validate", headers=headers).json()
        assert val["is_valid"] is True

        # 7. Save draft -> ready -> publish
        c.patch(f"/api/v1/timetable/versions/{auto_vid}/status", headers=headers, json={"status": "READY_FOR_REVIEW"})
        pub = c.patch(f"/api/v1/timetable/versions/{auto_vid}/status", headers=headers, json={"status": "PUBLISHED", "confirm_publish": True}).json()
        assert pub["status"] == "PUBLISHED"

        # 8. Export to Excel and verify content
        xlsx_res = c.get(f"/api/v1/export/versions/{auto_vid}/classes?mode=class-individual&division_id={div['id']}", headers=headers)
        assert xlsx_res.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
        assert wb.sheetnames == ["SE-INT"]
        ws = wb["SE-INT"]
        content = "\n".join(str(ws.cell(r, col).value) for r in range(1, ws.max_row + 1) for col in range(1, ws.max_column + 1) if ws.cell(r, col).value)
        assert "INTS" in content
        assert "INTF" in content
