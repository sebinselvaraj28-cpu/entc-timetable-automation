"""Idempotent database bootstrap and default ENTC academic seed for V2."""
from __future__ import annotations

import json
import os
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.academic import (
    AcademicLoad,
    AcademicTerm,
    BatchGroup,
    Division,
    Faculty,
    Room,
    ScheduleSetting,
    Subject,
)
from app.models.system import User

DEFAULT_SCHEDULE_CONFIG = {
    "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
    "periods": [
        {"period_no": 1, "label": "P1", "start_time": "09:00", "end_time": "10:00", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 2, "label": "P2", "start_time": "10:00", "end_time": "11:00", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 3, "label": "P3", "start_time": "11:45", "end_time": "12:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 4, "label": "P4", "start_time": "12:45", "end_time": "13:45", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 5, "label": "P5", "start_time": "14:00", "end_time": "15:00", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 6, "label": "P6", "start_time": "15:00", "end_time": "16:00", "duration_minutes": 60, "is_p7": False, "is_locked": False},
        {"period_no": 7, "label": "P7", "start_time": "16:00", "end_time": "16:45", "duration_minutes": 45, "is_p7": True, "is_locked": False},
    ],
    "breaks": [
        {"id": "long_break", "label": "LONG BREAK", "after_period": 2, "start_time": "11:00", "end_time": "11:45", "duration_minutes": 45},
        {"id": "short_break", "label": "SHORT BREAK", "after_period": 4, "start_time": "13:45", "end_time": "14:00", "duration_minutes": 15},
    ],
    "p7_duration_minutes": 45,
    "p7_locked": False,
    "lab_target_utilization_pct": 50.0,
}


def seed_initial_data(db: Session) -> dict[str, str]:
    """Populate baseline ENTC academic structure if database is empty."""
    # 1. Admin user
    if db.query(User).count() == 0:
        initial_pw = os.getenv("INITIAL_ADMIN_PASSWORD", "").strip()
        if not initial_pw and settings.ENVIRONMENT != "production":
            initial_pw = "EntcAdmin@2026"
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

    # 2. Schedule settings
    if not db.query(ScheduleSetting).filter(ScheduleSetting.key == "schedule_config").first():
        db.add(
            ScheduleSetting(
                key="schedule_config",
                value_json=json.dumps(DEFAULT_SCHEDULE_CONFIG),
                description="Period timings, break bands, P7 configuration, and lab target utilization.",
            )
        )

    # 3. Term
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if term is None:
        term = AcademicTerm(name="Current Academic Term", is_active=True)
        db.add(term)
        db.flush()

    # 4. Rooms (5 Classrooms + 7 Labs)
    if db.query(Room).count() == 0:
        rooms_seed = [
            ("326", "Classroom 326", "CLASSROOM"),
            ("325", "Classroom 325", "CLASSROOM"),
            ("331", "Classroom 331", "CLASSROOM"),
            ("328", "Classroom 328", "CLASSROOM"),
            ("321", "Classroom 321", "CLASSROOM"),
            ("202", "Lab 202 (Basic Electronics)", "LAB"),
            ("204", "Lab 204 (Communication)", "LAB"),
            ("329", "Lab 329 (VLSI / Embedded)", "LAB"),
            ("329A", "Lab 329A (Microcontroller)", "LAB"),
            ("333", "Lab 333 (DSP / Computing)", "LAB"),
            ("333A", "Lab 333A (Project / IoT)", "LAB"),
            ("334", "Lab 334 (Networks / Microwave)", "LAB"),
        ]
        for code, name, rtype in rooms_seed:
            db.add(Room(code=code, name=name, room_type=rtype, active=True, notes=""))
        db.flush()

    rooms_by_code = {r.code: r for r in db.query(Room).all()}

    # 5. Divisions & Batches
    if db.query(Division).filter(Division.term_id == term.id).count() == 0:
        divs_seed = [
            ("SE-A", "SE", "326", ["A1", "A2", "A3"]),
            ("SE-B", "SE", "325", ["B1", "B2", "B3"]),
            ("TE-A", "TE", "331", ["T1", "T2", "T3"]),
            ("TE-B", "TE", "328", ["T4", "T5", "T6"]),
            ("BE", "BE", "321", ["BE1", "BE2", "BE3"]),
        ]
        for d_name, yr, home_code, batch_names in divs_seed:
            home_room = rooms_by_code.get(home_code)
            div = Division(
                term_id=term.id,
                name=d_name,
                year_level=yr,
                home_room_id=home_room.id if home_room else None,
            )
            db.add(div)
            db.flush()
            for b_name in batch_names:
                db.add(BatchGroup(division_id=div.id, name=b_name, group_type="FIXED_BATCH"))
        db.flush()

    # 6. Faculty (including NONE external faculty)
    if db.query(Faculty).count() == 0:
        faculty_seed = [
            ("NONE", "External / Non-Department Faculty", "#64748B", True),
            ("DDK", "Prof. D. D. Kulkarni", "#2563EB", False),
            ("VMJ", "Prof. V. M. Joshi", "#7C3AED", False),
            ("KDP", "Prof. K. D. Patil", "#059669", False),
            ("TGT", "Prof. T. G. Thakare", "#D97706", False),
            ("DAJ", "Prof. D. A. Jadhav", "#DC2626", False),
            ("JDP", "Prof. J. D. Patil", "#0891B2", False),
            ("CHJ", "Prof. C. H. Joshi", "#DB2777", False),
            ("AOV", "Prof. A. O. Verma", "#4F46E5", False),
            ("MS", "Prof. M. Sharma", "#65A30D", False),
            ("HN", "Prof. H. Nair", "#0D9488", False),
            ("SD", "Prof. S. Deshmukh", "#EA580C", False),
            ("PDA", "Prof. P. D. Kulkarni", "#9333EA", False),
        ]
        for code, full_name, color_hex, is_ext in faculty_seed:
            db.add(
                Faculty(
                    code=code,
                    full_name=full_name,
                    color_hex=color_hex,
                    is_external=is_ext,
                    max_weekly_hours=None if is_ext else 20,
                    max_daily_hours=None if is_ext else 4,
                    max_consecutive_hours=None if is_ext else 3,
                    active=True,
                )
            )
        db.flush()

    # 7. Baseline Subjects & Academic Loads (if empty)
    if db.query(Subject).count() == 0:
        subj_seed = [
            ("PCC-201-ETC", "Signals & Systems", "S&S", "REGULAR", True, "COORDINATED"),
            ("PCC-202-ETC", "Analog Circuits", "AC", "REGULAR", True, "COORDINATED"),
            ("PCC-203-ETC", "Digital Logic Design", "DLD", "REGULAR", True, "COORDINATED"),
            ("AEC-282-ETC", "Marathi / Ability Enhancement", "MAR", "REGULAR", True, "INDEPENDENT"),
            ("VSE-281-ETC", "ESDL Workshop", "ESDL", "REGULAR", True, "INDEPENDENT"),
            ("PCC-301-ETC", "Digital Signal Processing", "DSP", "REGULAR", True, "COORDINATED"),
            ("PCC-302-ETC", "Microcontrollers", "MC", "REGULAR", True, "COORDINATED"),
            ("PCC-303-ETC", "Electromagnetics", "EM", "REGULAR", True, "COORDINATED"),
            ("PCC-401-ETC", "VLSI Design", "VLSI", "REGULAR", True, "COORDINATED"),
            ("PCC-402-ETC", "Embedded Systems", "ES", "REGULAR", True, "COORDINATED"),
            ("TRN-APT", "Aptitude Training", "APT", "TRAINING", False, "COORDINATED"),
            ("TRN-SS", "Soft Skills", "SS", "TRAINING", False, "COORDINATED"),
        ]
        for code, name, short_name, kind, comp, mode in subj_seed:
            db.add(
                Subject(
                    code=code,
                    name=name,
                    short_name=short_name,
                    subject_kind=kind,
                    is_compulsory=comp,
                    batch_scheduling_mode=mode,
                )
            )
        db.flush()

    if db.query(AcademicLoad).filter(AcademicLoad.term_id == term.id).count() == 0:
        divs = {d.name: d for d in db.query(Division).filter(Division.term_id == term.id).all()}
        facs = {f.code: f for f in db.query(Faculty).all()}
        subjs = {s.short_name: s for s in db.query(Subject).all()}
        batches_by_div = {}
        for d in divs.values():
            batches_by_div[d.name] = [b.id for b in db.query(BatchGroup).filter(BatchGroup.division_id == d.id).order_by(BatchGroup.id).all()]

        sample_loads = [
            ("SE-A", "S&S", "DDK", "THEORY", 3, 1, []),
            ("SE-A", "AC", "KDP", "THEORY", 3, 1, []),
            ("SE-A", "DLD", "TGT", "THEORY", 3, 1, []),
            ("SE-A", "APT", "NONE", "TRAINING", 2, 1, []),
            ("SE-A", "AC", "KDP", "PRACTICAL", 2, 2, batches_by_div.get("SE-A", [])[:2]),
            ("SE-A", "ESDL", "VMJ", "PRACTICAL", 2, 2, batches_by_div.get("SE-A", [])[:1]),
            ("SE-B", "S&S", "DDK", "THEORY", 3, 1, []),
            ("SE-B", "AC", "DAJ", "THEORY", 3, 1, []),
            ("SE-B", "DLD", "JDP", "THEORY", 3, 1, []),
            ("SE-B", "AC", "DAJ", "PRACTICAL", 2, 2, batches_by_div.get("SE-B", [])[:2]),
            ("TE-A", "DSP", "CHJ", "THEORY", 3, 1, []),
            ("TE-A", "MC", "AOV", "THEORY", 3, 1, []),
            ("TE-A", "EM", "MS", "THEORY", 3, 1, []),
            ("TE-A", "DSP", "CHJ", "PRACTICAL", 2, 2, batches_by_div.get("TE-A", [])[:2]),
            ("TE-B", "DSP", "HN", "THEORY", 3, 1, []),
            ("TE-B", "MC", "SD", "THEORY", 3, 1, []),
            ("TE-B", "EM", "PDA", "THEORY", 3, 1, []),
            ("TE-B", "MC", "SD", "PRACTICAL", 2, 2, batches_by_div.get("TE-B", [])[:2]),
            ("BE", "VLSI", "KDP", "THEORY", 3, 1, []),
            ("BE", "ES", "AOV", "THEORY", 3, 1, []),
            ("BE", "SS", "NONE", "TRAINING", 2, 1, []),
            ("BE", "VLSI", "KDP", "PRACTICAL", 2, 2, batches_by_div.get("BE", [])[:2]),
        ]
        for d_name, s_short, f_code, stype, hrs, bsize, gids in sample_loads:
            div = divs.get(d_name)
            subj = subjs.get(s_short)
            fac = facs.get(f_code)
            if div and subj:
                db.add(
                    AcademicLoad(
                        term_id=term.id,
                        division_id=div.id,
                        subject_id=subj.id,
                        faculty_id=fac.id if fac else None,
                        session_type=stype,
                        weekly_hours=hrs,
                        block_size=bsize,
                        group_ids_json=json.dumps(gids),
                        is_mandatory=True,
                        active=True,
                    )
                )

    db.commit()
    return {"status": "seeded", "term": term.name}
