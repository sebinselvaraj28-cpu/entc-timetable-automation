"""Automated Excel export layout, footer toggle, category separation, and security tests."""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_tmp_dir = tempfile.mkdtemp(prefix="entc_v2_export_test_")
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmp_dir) / 'export_v2.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long-12345"
os.environ["INITIAL_ADMIN_PASSWORD"] = "TestAdmin@2026"

from app.core.database import Base, get_db  # noqa: E402
from app.core.security import login_rate_limiter  # noqa: E402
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
def init_export_db():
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


@pytest.fixture()
def auth_client():
    with TestClient(app) as c:
        login_rate_limiter.reset("testclient:admin")
        res = c.post("/api/v1/auth/login", json={"username": "admin", "password": "TestAdmin@2026"})
        token = res.json()["access_token"]
        yield c, {"Authorization": f"Bearer {token}"}


def test_excel_exports_reference_styling_footer_toggles_and_sanitization(auth_client):
    c, headers = auth_client
    term_id = c.get("/api/v1/setup/terms", headers=headers).json()[0]["id"]
    divs = c.get(f"/api/v1/setup/divisions?term_id={term_id}", headers=headers).json()
    rooms = c.get("/api/v1/setup/rooms", headers=headers).json()
    subjs = c.get("/api/v1/setup/subjects", headers=headers).json()

    # Create a blank version with a 2h practical and a formula-injection label
    blank = c.post(
        "/api/v1/timetable/versions/blank",
        headers=headers,
        json={"term_id": term_id, "name": "Export Check"},
    ).json()
    vid = blank["id"]
    lab = next(r for r in rooms if r["room_type"] == "LAB")
    c.post(
        f"/api/v1/timetable/versions/{vid}/sessions",
        headers=headers,
        json={
            "division_id": divs[0]["id"],
            "subject_id": subjs[0]["id"],
            "room_id": lab["id"],
            "day_of_week": 0,
            "start_period": 1,
            "duration_periods": 2,
            "session_type": "PRACTICAL",
            "custom_label": "=CMD('calc')",
        },
    )

    # 1. Consolidated Classes with all footers disabled -> omitted
    res_no_footer = c.get(
        f"/api/v1/export/versions/{vid}/classes?mode=class-consolidated"
        "&include_subject_legend=false&include_faculty_legend=false"
        "&include_signature_section=false&include_faculty_summary=false",
        headers=headers,
    )
    assert res_no_footer.status_code == 200
    wb1 = openpyxl.load_workbook(io.BytesIO(res_no_footer.content))
    assert wb1.sheetnames == ["SE-A", "SE-B", "TE-A", "TE-B", "BE"]
    ws_sea = wb1["SE-A"]
    assert ws_sea.page_setup.orientation == ws_sea.ORIENTATION_LANDSCAPE
    assert ws_sea.cell(4, 1).font.name == "Times New Roman"
    assert len(ws_sea.merged_cells.ranges) > 0

    all_values_1 = [
        str(ws_sea.cell(r, col).value)
        for r in range(1, ws_sea.max_row + 1)
        for col in range(1, ws_sea.max_column + 1)
        if ws_sea.cell(r, col).value is not None
    ]
    joined_1 = "\n".join(all_values_1)
    assert "Name of Subject" not in joined_1
    assert "Name of faculty" not in joined_1
    assert "Time table In charge" not in joined_1
    # Formula injection neutralized with leading apostrophe
    assert "'=CMD('calc')" in joined_1

    # 2. Consolidated Classes with all footers enabled -> included
    res_with_footer = c.get(
        f"/api/v1/export/versions/{vid}/classes?mode=class-consolidated"
        "&include_subject_legend=true&include_faculty_legend=true"
        "&include_signature_section=true&include_faculty_summary=true",
        headers=headers,
    )
    assert res_with_footer.status_code == 200
    wb2 = openpyxl.load_workbook(io.BytesIO(res_with_footer.content))
    ws2 = wb2["SE-A"]
    joined_2 = "\n".join(
        str(ws2.cell(r, col).value)
        for r in range(1, ws2.max_row + 1)
        for col in range(1, ws2.max_column + 1)
        if ws2.cell(r, col).value is not None
    )
    assert "Name of Subject" in joined_2
    assert "Time table In charge" in joined_2
    assert "HOD(ENTC)" in joined_2

    # 3. Separate Lab Consolidated & Faculty Consolidated workbooks
    res_labs = c.get(f"/api/v1/export/versions/{vid}/labs?mode=lab-consolidated", headers=headers)
    assert res_labs.status_code == 200
    wb_labs = openpyxl.load_workbook(io.BytesIO(res_labs.content))
    assert all(name.startswith("Lab ") for name in wb_labs.sheetnames)

    res_fac = c.get(f"/api/v1/export/versions/{vid}/faculty?mode=faculty-consolidated", headers=headers)
    assert res_fac.status_code == 200
    wb_fac = openpyxl.load_workbook(io.BytesIO(res_fac.content))
    assert "NONE" not in wb_fac.sheetnames
