import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend").resolve()))

from app.core.config import settings
from app.core.database import SessionLocal
from app.seed.init_db import init_database
from app.services.timetable_views import build_version_projections
from app.services.v18_consolidation import create_recoverable_backup, run_v18_consolidation

db_path = Path(settings.DATABASE_URL.replace("sqlite:///", "")).resolve()
backup_dir = Path(settings.BACKUP_DIR).resolve()
existing_bk = sorted(backup_dir.glob("pre_v18_consolidation_v1_v2_v3_v4_*.db"))
if existing_bk:
    bk_path = existing_bk[0]
    for extra_bk in existing_bk[1:]:
        extra_bk.unlink(missing_ok=True)
else:
    bk_path = create_recoverable_backup(db_path, backup_dir)
print(f"Verified recoverable pre-consolidation backup: {bk_path}")

init_database()
db = SessionLocal()
try:
    res = run_v18_consolidation(db, v2_id=43, v3_se_id=44, v4_te_id=45, actor_username="admin")
    print("Consolidation Result:", res)
    proj = build_version_projections(db, res["consolidated_version_id"])
    print("Version:", proj["version"])
    print("Hard conflicts:", proj["cross_check"]["hard_conflicts"])
    print("Unscheduled mandatory:", proj["unscheduled_report"])
    print("Checks:", proj["cross_check"]["checks"])
    print("Weekly summary:")
    for w in proj["weekly_summary"]:
        print(" ", w)
    print("BE sessions summary:")
    for s in sorted([x for x in proj["sessions"] if x["division_name"] == "BE"], key=lambda x: (x["day_of_week"], x["start_period"], x.get("practical_group_name") or "")):
        print(f"  D{s['day_of_week']} P{s['start_period']}x{s['duration_periods']} {s['subject_short_name'] or s['custom_label']} ({s['display_faculty_code']}) grp={s['practical_group_name']} rm={s['room_code']} prov={s['is_provisional']}")
finally:
    db.close()
