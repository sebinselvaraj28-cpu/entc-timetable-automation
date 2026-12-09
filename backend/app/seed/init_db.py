"""Database table creation, safe schema upgrade migration, and Term-II seed bootstrap."""
import json
from sqlalchemy import schema, text
from sqlalchemy.orm import Session

from app.core.database import Base, SessionLocal, engine
import app.models  # noqa: F401  # Ensure all ORM models register on Base.metadata
from app.models.academic import AcademicTerm, Faculty, TimeSlot
from app.models.system import SystemSetting
from app.seed.term2_seed import seed_term2_data

FACULTY_COLOR_PALETTE = {
    "DDK": "#2563EB",
    "VMJ": "#7C3AED",
    "KDP": "#059669",
    "TGT": "#D97706",
    "DAJ": "#DC2626",
    "JDP": "#0891B2",
    "CHJ": "#DB2777",
    "AOV": "#4F46E5",
    "MS": "#65A30D",
    "HN": "#0D9488",
    "SD": "#EA580C",
    "PDA": "#9333EA",
    "RUY": "#0284C7",
    "DG": "#BE123C",
    "PVK": "#15803D",
    "PG": "#B45309",
    "PW": "#334155",
}


def _ensure_upgrade_columns() -> None:
    """Safely add upgrade columns on existing SQLite databases without losing data."""
    if engine.dialect.name != "sqlite":
        return
    migrations = [
        ("faculty", "color_hex", "VARCHAR(20)"),
        ("faculty", "max_daily_hours", "INTEGER"),
        ("faculty", "max_consecutive_hours", "INTEGER"),
        ("subjects", "subject_kind", "VARCHAR(30) DEFAULT 'REGULAR'"),
        ("subjects", "is_compulsory", "BOOLEAN DEFAULT 1"),
        ("subjects", "is_archived", "BOOLEAN DEFAULT 0"),
        ("subjects", "preferred_periods_json", "TEXT DEFAULT '[]'"),
        ("subjects", "division_scope_json", "TEXT DEFAULT '[]'"),
        ("subjects", "batch_scheduling_mode", "VARCHAR(20) DEFAULT 'COORDINATED'"),
        ("special_activities", "subject_id", "INTEGER"),
        ("special_activities", "faculty_id", "INTEGER"),
        ("special_activities", "practical_group_id", "INTEGER"),
        ("special_activities", "room_id", "INTEGER"),
        ("special_activities", "duration_minutes", "INTEGER"),
        ("special_activities", "is_locked", "BOOLEAN DEFAULT 0"),
        ("special_activities", "custom_label", "VARCHAR(120)"),
        ("teaching_requirements", "verification_status", "VARCHAR(30) DEFAULT 'CONFIRMED'"),
        ("teaching_requirements", "source_type", "VARCHAR(30) DEFAULT 'LOAD_SHEET'"),
        ("teaching_requirements", "preferred_periods_json", "TEXT DEFAULT '[]'"),
        ("teaching_requirements", "is_supplementary", "BOOLEAN DEFAULT 0"),
        ("scheduled_sessions", "sync_group_id", "VARCHAR(64)"),
        ("scheduled_sessions", "split_group_id", "VARCHAR(64)"),
        ("scheduled_sessions", "split_part_index", "INTEGER"),
        ("scheduled_sessions", "custom_label", "VARCHAR(120)"),
        ("schedule_versions", "version_type", "VARCHAR(20)"),
        ("schedule_versions", "is_approved", "BOOLEAN DEFAULT 0"),
        ("schedule_versions", "parent_version_id", "INTEGER"),
    ]
    with engine.begin() as conn:
        for table, col, col_type in migrations:
            rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            existing = {r[1] for r in rows}
            if col not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
        conn.execute(text("UPDATE schedule_versions SET version_type = 'STANDARD' WHERE version_type IS NULL"))
        conn.execute(text("UPDATE schedule_versions SET is_approved = 1 WHERE status = 'PUBLISHED' AND (is_approved IS NULL OR is_approved = 0)"))
        conn.execute(text("UPDATE subjects SET subject_kind = 'REGULAR' WHERE subject_kind IS NULL"))
        conn.execute(text("UPDATE subjects SET is_compulsory = 1 WHERE is_compulsory IS NULL"))
        conn.execute(text("UPDATE subjects SET is_archived = 0 WHERE is_archived IS NULL"))
        conn.execute(text("UPDATE subjects SET preferred_periods_json = '[]' WHERE preferred_periods_json IS NULL"))
        conn.execute(text("UPDATE subjects SET division_scope_json = '[]' WHERE division_scope_json IS NULL"))
        conn.execute(text("UPDATE subjects SET batch_scheduling_mode = 'COORDINATED' WHERE batch_scheduling_mode IS NULL"))
        conn.execute(text("UPDATE subjects SET batch_scheduling_mode = 'INDEPENDENT' WHERE code IN ('AEC-282-ETC', 'VSE-281-ETC')"))
        conn.execute(text("UPDATE special_activities SET is_locked = 0 WHERE is_locked IS NULL"))
        conn.execute(text("UPDATE teaching_requirements SET verification_status = attribution_status WHERE verification_status IS NULL"))
        conn.execute(text("UPDATE teaching_requirements SET source_type = 'LOAD_SHEET' WHERE source_type IS NULL"))
        conn.execute(text("UPDATE teaching_requirements SET preferred_periods_json = '[]' WHERE preferred_periods_json IS NULL"))
        conn.execute(text("UPDATE teaching_requirements SET is_supplementary = 0 WHERE is_supplementary IS NULL"))

        # Make teaching_requirements.load_row_id and faculty_id nullable on legacy SQLite tables
        tr_cols = conn.execute(text("PRAGMA table_info(teaching_requirements)")).fetchall()
        nn_map = {r[1]: r[3] for r in tr_cols}
        need_tr_rebuild = nn_map.get("load_row_id") == 1 or nn_map.get("faculty_id") == 1
        col_names = [r[1] for r in tr_cols]

    if need_tr_rebuild:
        cols_csv = ", ".join(col_names)
        create_ddl = str(schema.CreateTable(Base.metadata.tables["teaching_requirements"]).compile(engine))
        raw = engine.raw_connection()
        try:
            raw.commit()
            cur = raw.cursor()
            cur.execute("PRAGMA foreign_keys=OFF")
            cur.execute("PRAGMA legacy_alter_table=ON")
            cur.execute("BEGIN")
            cur.execute("ALTER TABLE teaching_requirements RENAME TO _teaching_requirements_legacy")
            cur.execute(create_ddl)
            cur.execute(f"INSERT INTO teaching_requirements ({cols_csv}) SELECT {cols_csv} FROM _teaching_requirements_legacy")
            cur.execute("DROP TABLE _teaching_requirements_legacy")
            raw.commit()
            cur.execute("PRAGMA legacy_alter_table=OFF")
            cur.execute("PRAGMA foreign_keys=ON")
        finally:
            raw.close()


def _ensure_faculty_colors_and_thresholds(db) -> None:
    for fac in db.query(Faculty).all():
        if not fac.color_hex:
            fac.color_hex = FACULTY_COLOR_PALETTE.get(fac.code, "#1E3A5F")
    if not db.query(SystemSetting).filter(SystemSetting.key == "workload_thresholds").first():
        db.add(
            SystemSetting(
                key="workload_thresholds",
                value_json=json.dumps(
                    {
                        "max_daily_hours": 4,
                        "max_weekly_hours": 20,
                        "max_consecutive_hours": 3,
                        "allow_yellow_warnings": True,
                    }
                ),
                description="Configurable daily, weekly, and consecutive faculty workload warning thresholds.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "lab_utilization_config").first():
        db.add(
            SystemSetting(
                key="lab_utilization_config",
                value_json=json.dumps({"target_utilization_pct": 50.0, "working_hours_per_day": 6}),
                description="Target weekly laboratory utilization threshold and working hours per weekday.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "export_signatories").first():
        db.add(
            SystemSetting(
                key="export_signatories",
                value_json=json.dumps({"tt_incharge": "", "hod": "", "dean_academics": "", "wef_date": ""}),
                description="Configured signatory labels and WEF effective date printed on official exports.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "export_section_preferences").first():
        db.add(
            SystemSetting(
                key="export_section_preferences",
                value_json=json.dumps(
                    {
                        "include_subject_legend": True,
                        "include_faculty_legend": True,
                        "include_faculty_summary": True,
                        "include_tt_incharge_sig": False,
                        "include_hod_sig": False,
                        "include_dean_sig": False,
                    }
                ),
                description="Remembered checkbox toggles for Optional Timetable Export Sections below official Excel timetables.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "constraint_policy").first():
        db.add(
            SystemSetting(
                key="constraint_policy",
                value_json=json.dumps(
                    {
                        "enforce_faculty_clash": True,
                        "enforce_lab_clash": True,
                        "enforce_classroom_clash": True,
                        "enforce_locked_blocks": True,
                        "enforce_max_2_practical_slots": True,
                        "enforce_min_3_lecture_mornings": True,
                        "enforce_classroom_only_theory": True,
                        "enforce_lab_only_practical": False,
                        "enforce_p7_outside_syllabus": True,
                        "morning_periods": [1, 2],
                    }
                ),
                description="Hard vs soft scheduling constraint toggles confirmed during curriculum verification.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification").first():
        db.add(
            SystemSetting(
                key="curriculum_verification",
                value_json=json.dumps(
                    {
                        "status": "PENDING_REVIEW",
                        "approved_by": None,
                        "approved_at": None,
                        "adapted_handmade_version": "v1_org",
                        "baseline_version": "v1",
                        "notes": "Compare handmade vs generated workbooks and confirm academic load before building new timetables.",
                    }
                ),
                description="Academic load and curriculum verification sign-off state for V17 Manual Builder.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "timetable_schedule_config").first():
        term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
        slot_by_period: dict[int, TimeSlot] = {}
        if term:
            for ts in (
                db.query(TimeSlot)
                .filter(TimeSlot.term_id == term.id, TimeSlot.day_of_week == 0)
                .order_by(TimeSlot.period_no)
                .all()
            ):
                slot_by_period[ts.period_no] = ts
        p2 = slot_by_period.get(2)
        p3 = slot_by_period.get(3)
        p4 = slot_by_period.get(4)
        p5 = slot_by_period.get(5)
        p7 = slot_by_period.get(7)
        long_start = p2.end_time if p2 else "10:45"
        long_end = p3.start_time if p3 else "11:30"
        short_start = p4.end_time if p4 else "13:30"
        short_end = p5.start_time if p5 else "13:45"

        def _mins_between(s: str, e: str, fallback: int) -> int:
            try:
                sh, sm = map(int, s.split(":"))
                eh, em = map(int, e.split(":"))
                diff = (eh * 60 + em) - (sh * 60 + sm)
                return diff if diff > 0 else fallback
            except Exception:
                return fallback

        p7_start = p7.start_time if p7 else short_end
        if p7 is None:
            p7_start = "15:45"
        p7_dur = p7.duration_minutes if p7 else 45
        p7_end = p7.end_time if p7 else "16:30"
        p7_mode = "30m" if p7_dur == 30 else ("45m" if p7_dur == 45 else "CUSTOM")
        periods_cfg = [
            {
                "period_no": p,
                "label": f"P{p}",
                "start_time": slot_by_period[p].start_time if p in slot_by_period else f"{8 + p:02d}:45",
                "end_time": slot_by_period[p].end_time if p in slot_by_period else f"{9 + p:02d}:45",
                "duration_minutes": slot_by_period[p].duration_minutes if p in slot_by_period else (45 if p == 7 else 60),
                "slot_category": slot_by_period[p].slot_category if p in slot_by_period else ("P7_SPECIAL" if p == 7 else "REGULAR"),
            }
            for p in sorted(slot_by_period.keys()) or list(range(1, 8))
        ]
        db.add(
            SystemSetting(
                key="timetable_schedule_config",
                value_json=json.dumps(
                    {
                        "periods": periods_cfg,
                        "breaks": [
                            {
                                "id": "long_break",
                                "label": "LONG BREAK",
                                "after_period": 2,
                                "start_time": long_start,
                                "end_time": long_end,
                                "duration_minutes": _mins_between(long_start, long_end, 45),
                                "color": "#FFF9C4",
                            },
                            {
                                "id": "short_break",
                                "label": "SHORT BREAK",
                                "after_period": 4,
                                "start_time": short_start,
                                "end_time": short_end,
                                "duration_minutes": _mins_between(short_start, short_end, 15),
                                "color": "#FFF9C4",
                            },
                        ],
                        "p7_config": {
                            "mode": p7_mode,
                            "duration_minutes": p7_dur,
                            "start_time": p7_start,
                            "end_time": p7_end,
                            "entire_p7_locked": False,
                        },
                    }
                ),
                description="Centralized period, break band, and flexible P7 timing/lock configuration.",
            )
        )
    if not db.query(SystemSetting).filter(SystemSetting.key == "room_practical_default_v1").first():
        pol_row = db.query(SystemSetting).filter(SystemSetting.key == "constraint_policy").first()
        if pol_row and pol_row.value_json:
            try:
                pol_data = json.loads(pol_row.value_json)
                if isinstance(pol_data, dict):
                    pol_data["enforce_lab_only_practical"] = False
                    pol_row.value_json = json.dumps(pol_data)
            except (ValueError, TypeError):
                pass
        db.add(
            SystemSetting(
                key="room_practical_default_v1",
                value_json=json.dumps({"classroom_practical_allowed_by_default": True}),
                description="One-time migration enabling classroom-as-practical allocations by default without yellow warnings.",
            )
        )
    db.commit()


def _ensure_non_admin_disabled(db: Session) -> None:
    """Deactivate legacy non-ADMIN accounts while preserving historical rows and audit references."""
    from app.models.system import User

    non_admins = db.query(User).filter(User.role != "ADMIN", User.active.is_(True)).all()
    if non_admins:
        for u in non_admins:
            u.active = False
        db.commit()


def init_database() -> dict:
    """Create tables if needed, migrate new columns, and ensure Term-II data is seeded."""
    Base.metadata.create_all(bind=engine)
    _ensure_upgrade_columns()
    db = SessionLocal()
    try:
        res = seed_term2_data(db)
        _ensure_faculty_colors_and_thresholds(db)
        _ensure_non_admin_disabled(db)
        return res
    finally:
        db.close()


if __name__ == "__main__":
    result = init_database()
    print(f"Database initialized: {result}")
