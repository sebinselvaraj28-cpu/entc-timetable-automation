"""Integration test running the CP-SAT solver on the validated Term-II dataset."""
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import Base
from app.models.academic import AcademicTerm
from app.seed.term2_seed import seed_term2_data
from app.services.scheduler_bridge import generate_and_persist_schedule


@pytest.fixture()
def isolated_term2_db(tmp_path):
    db_file = tmp_path / "term2_fresh.db"
    fresh_eng = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=fresh_eng)
    FreshSession = sessionmaker(autocommit=False, autoflush=False, bind=fresh_eng)
    yield FreshSession
    fresh_eng.dispose()


def test_term2_master_generation_and_audit(isolated_term2_db):
    db = isolated_term2_db()
    try:
        seed_term2_data(db)
        term = db.query(AcademicTerm).filter(AcademicTerm.name == "2026-27 Term-II").one()
        version, out = generate_and_persist_schedule(
            db=db,
            term_id=term.id,
            name="Term-II Master Baseline v1",
            created_by="pytest",
            publish=True,
        )
        assert version.id > 0
        assert out.cross_check.passed, f"Hard conflicts: {out.cross_check.hard_conflicts}"

        div_map = {m.division_name: m for m in out.occupancy.division_metrics}
        # TE-A and TE-B must fit 30/30 completely!
        assert div_map["TE-A"].required_hours == 30
        assert div_map["TE-A"].scheduled_hours == 30
        assert div_map["TE-A"].status == "COMPLETE"

        assert div_map["TE-B"].required_hours == 30
        assert div_map["TE-B"].scheduled_hours == 30
        assert div_map["TE-B"].status == "COMPLETE"

        # Combined BE (12 TH + 1 provisional PROJ + 8 operational PR = 21h) must fit completely!
        assert div_map["BE"].scheduled_hours == div_map["BE"].required_hours
        assert div_map["BE"].status == "COMPLETE"

        # SE-A (33h) and SE-B (34h) maximize 30 P1-P6 slots and explicitly report overflow
        assert div_map["SE-A"].required_hours == 33
        assert div_map["SE-A"].scheduled_hours == 30
        assert div_map["SE-A"].status == "PARTIALLY SCHEDULED"

        assert div_map["SE-B"].required_hours == 34
        assert div_map["SE-B"].scheduled_hours == 30
        assert div_map["SE-B"].status == "PARTIALLY SCHEDULED"

        # All practicals for SE-A and SE-B must be 100% scheduled
        assert div_map["SE-A"].practical_occupancy_hours == 12
        assert div_map["SE-B"].practical_occupancy_hours == 12

        # RUY Comp | IOT excluded
        ruy_metric = next(m for m in out.occupancy.faculty_metrics if m.code == "RUY")
        assert ruy_metric.required_teaching_hours == 13  # 1+6 (SE-B ESD) + 6 (TE-B Solar)

        # Single VMJ / PG Marathi session
        mar_th = [
            s
            for s in out.sessions
            if s.division_name == "SE-A" and "Marathi" in s.subject_name and s.session_type == "THEORY"
        ]
        assert len(mar_th) == 1
        assert mar_th[0].display_faculty_code == "VMJ / PG"

        # Strict P1-P6 boundary
        assert all(1 <= s.start_period <= 6 for s in out.sessions)

        # Strict Rules 1, 2, 3 validation across all 5 divisions
        assert out.cross_check.checks["max_2_practical_slots_per_day"] is True
        assert out.cross_check.checks["min_3_lecture_only_mornings"] is True
        assert out.cross_check.checks["morning_practicals_max_2_days"] is True
        for w in out.weekly_summary:
            assert w.max_daily_practical_slots <= 2
            assert w.lecture_only_mornings >= 3
            assert w.morning_p1_p2_practical_days <= 2
            assert w.preferred_two_day_achieved is True
        w_be = next(w for w in out.weekly_summary if w.division_name == "BE")
        assert sum(w_be.daily_gap_periods.values()) <= 2
    finally:
        db.close()
