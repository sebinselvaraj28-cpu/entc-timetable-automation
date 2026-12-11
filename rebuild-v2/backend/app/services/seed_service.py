"""Idempotent database bootstrap for V2: admin, schedule settings and the verified Term-II academic data."""
from __future__ import annotations

import json
import os
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.academic import AcademicTerm, Division, Faculty, ScheduleSetting, Subject
from app.models.system import User
from app.services.academic_import import import_dataset

DEFAULT_SCHEDULE_CONFIG = {
    "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
    # Verified against reference-data/reference timetable_format.jpeg and the V1 bell schedule.
    "periods": [
        {"period_no": 1, "label": "P1", "start_time": "08:45", "end_time": "09:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 2, "label": "P2", "start_time": "09:45", "end_time": "10:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 3, "label": "P3", "start_time": "11:30", "end_time": "12:30", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 4, "label": "P4", "start_time": "12:30", "end_time": "13:30", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 5, "label": "P5", "start_time": "13:45", "end_time": "14:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 6, "label": "P6", "start_time": "14:45", "end_time": "15:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 7, "label": "P7", "start_time": "15:45", "end_time": "16:30", "duration_minutes": 45, "is_p7": True, "is_locked": False},
    ],
    "breaks": [
        {"id": "long_break", "label": "BREAK", "after_period": 2, "start_time": "10:45", "end_time": "11:30", "duration_minutes": 45},
        {"id": "short_break", "label": "BREAK", "after_period": 4, "start_time": "13:30", "end_time": "13:45", "duration_minutes": 15},
    ],
    "p7_duration_minutes": 45,
    "p7_locked": False,
    # Historical fixed P7 activity per weekday index (0 = Monday); editable.
    "p7_default_activities": {"0": "CULTURAL ACTIVITY", "1": "SPORTS ACTIVITY", "2": "PRACTICE TEST", "3": "TG MEET", "4": "ZERO PERIOD"},
    "lab_target_utilization_pct": 50.0,
}


def seed_initial_data(db: Session) -> dict[str, str]:
    """Bootstrap admin + schedule settings, and import the verified academic data into an empty database."""
    if db.query(User).count() == 0:
        initial_pw = os.getenv("INITIAL_ADMIN_PASSWORD", "").strip()
        if initial_pw:
            db.add(
                User(
                    username="admin",
                    full_name="Department Timetable Administrator",
                    password_hash=hash_password(initial_pw),
                    role="ADMIN",
                    active=True,
                )
            )

    if not db.query(ScheduleSetting).filter(ScheduleSetting.key == "schedule_config").first():
        db.add(
            ScheduleSetting(
                key="schedule_config",
                value_json=json.dumps(DEFAULT_SCHEDULE_CONFIG),
                description="Period timings, break bands, P7 configuration, and lab target utilization.",
            )
        )

    if db.query(AcademicTerm).count() == 0:
        db.add(AcademicTerm(name="Current Academic Term", is_active=True))
    db.flush()

    # Import verified academic data only into an empty academic schema; never touches existing records.
    empty = (
        db.query(Division).count() == 0
        and db.query(Subject).count() == 0
        and db.query(Faculty).filter(Faculty.code != "NONE").count() == 0
    )
    term_name = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first().name
    if empty:
        db.commit()
        import_dataset(db, actor="system")
        term_name = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first().name
    else:
        db.commit()
    return {"status": "seeded" if empty else "existing", "term": term_name}
