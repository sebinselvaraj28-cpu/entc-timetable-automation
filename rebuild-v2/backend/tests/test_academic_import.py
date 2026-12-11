"""Tests for the verified academic data import (real Term-II dataset, not sample data)."""
from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="entc_v2_import_")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_tmp) / 'boot.db').as_posix()}"
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long-12345")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.database import Base  # noqa: E402
from app.models.academic import AcademicLoad, BatchGroup, Division, Faculty, Subject  # noqa: E402
from app.models.loadsheet import DataCorrection, LoadSheetRow  # noqa: E402
from app.services.academic_import import import_dataset, load_dataset, validate_dataset  # noqa: E402
from scripts.extract_legacy_dataset import extract  # noqa: E402

V1_SEED = Path(__file__).resolve().parents[3] / "backend" / "app" / "seed" / "term2_seed.py"


@pytest.fixture()
def db():
    engine = create_engine(f"sqlite:///{(Path(tempfile.mkdtemp(dir=_tmp)) / 't.db').as_posix()}", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    yield s
    s.close()


def test_snapshot_matches_v1_source_exactly():
    if not V1_SEED.exists():
        pytest.skip("V1 seed source not present in this checkout")
    assert extract(V1_SEED)["requirements"] == load_dataset()["requirements"]
    ds = load_dataset()
    assert (len(ds["faculty_data"]), len(ds["subjects_data"]), len(ds["raw_load_rows"]), len(ds["requirements"])) == (17, 22, 41, 68)


def test_import_creates_real_records_not_samples(db):
    rep = import_dataset(db)
    assert rep["errors"] == [] and rep["applied"] is True
    assert db.query(Faculty).filter(Faculty.is_external.is_(False)).count() == 17
    assert db.query(Faculty).filter(Faculty.code == "NONE", Faculty.is_external.is_(True)).count() == 1
    assert db.query(Subject).count() == 22
    assert {d.name for d in db.query(Division)} == {"SE-A", "SE-B", "TE-A", "TE-B", "BE"}
    assert db.query(BatchGroup).count() == 16
    assert db.query(LoadSheetRow).count() == 41
    assert db.query(DataCorrection).count() == 7
    # 68 derived requirements minus the excluded external Computer-dept IoT load
    assert db.query(AcademicLoad).count() == 67
    assert db.query(Faculty).filter(Faculty.code == "TGT").one().full_name == "Mrs. T. G. Thite"
    assert db.query(Subject).filter(Subject.code == "PCC-252-ETC").one().name == "Signals and System"


def test_import_is_idempotent(db):
    import_dataset(db)
    second = import_dataset(db)
    assert second["created"] == {}
    assert db.query(AcademicLoad).count() == 67 and db.query(Faculty).count() == 18


def test_dry_run_writes_nothing(db):
    rep = import_dataset(db, dry_run=True)
    assert rep["dry_run"] is True and rep["applied"] is False and rep["created"]["academic_loads"] == 67
    assert db.query(Faculty).count() == 0 and db.query(AcademicLoad).count() == 0


def test_existing_conflicting_records_are_reported_not_overwritten(db):
    db.add(Faculty(code="TGT", full_name="Prof. T. G. Thakare", color_hex="#000000"))
    db.commit()
    rep = import_dataset(db)
    assert any(c["entity"] == "faculty" and c["key"] == "TGT" for c in rep["conflicts"])
    assert db.query(Faculty).filter(Faculty.code == "TGT").one().full_name == "Prof. T. G. Thakare"


def test_excluded_external_load_is_preserved_but_not_scheduled(db):
    rep = import_dataset(db)
    assert [s["subject"] for s in rep["skipped"]] == ["EXT-COMP-IOT"]
    assert db.query(Subject).filter(Subject.code == "EXT-COMP-IOT").one().is_archived is True
    assert db.query(LoadSheetRow).filter(LoadSheetRow.raw_subject_name == "IOT").count() == 1


def test_marathi_and_esdl_are_independent_batches(db):
    import_dataset(db)
    modes = {s.code: s.batch_scheduling_mode for s in db.query(Subject)}
    assert modes["AEC-282-ETC"] == modes["VSE-281-ETC"] == "INDEPENDENT"
    assert modes["PCC-252-ETC"] == "COORDINATED"


def test_provisional_marathi_theory_keeps_both_faculty(db):
    import_dataset(db)
    load = db.query(AcademicLoad).filter(AcademicLoad.display_faculty_code == "VMJ / PG").one()
    assert load.faculty.code == "VMJ" and load.secondary_faculty.code == "PG"
    assert load.attribution_status == "PENDING_VERIFICATION" and load.is_provisional


def test_practical_loads_reference_valid_batches_of_same_division(db):
    import_dataset(db)
    batch = {b.id: b for b in db.query(BatchGroup)}
    for load in db.query(AcademicLoad).filter(AcademicLoad.session_type == "PRACTICAL"):
        for gid in json.loads(load.group_ids_json):
            assert batch[gid].division_id == load.division_id


def test_dataset_validation_detects_bad_references():
    ds = copy.deepcopy(load_dataset())
    ds["requirements"][0]["faculty_code"] = "ZZZ"
    ds["requirements"][2]["group_names"] = ["TB1"]  # SE-A load pointing at a TE-B batch
    errors, _, _ = validate_dataset(ds)
    assert any("unknown faculty ZZZ" in e for e in errors)
    assert any("belongs to TE-B" in e for e in errors)


def test_import_aborts_cleanly_on_invalid_dataset(db):
    ds = copy.deepcopy(load_dataset())
    ds["faculty_data"].append(ds["faculty_data"][0])
    rep = import_dataset(db, ds)
    assert rep["applied"] is False and rep["errors"] and db.query(Faculty).count() == 0
