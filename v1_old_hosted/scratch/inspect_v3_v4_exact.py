import sqlite3
conn = sqlite3.connect('backend/timetable.db')
conn.row_factory = sqlite3.Row

for vid, label in [(42, 'V1'), (43, 'V2'), (44, 'V3'), (45, 'V4')]:
    print(f"\n=== {label} (id={vid}) SESSIONS PER DIVISION ===")
    for r in conn.execute("""
        SELECT d.name as div, COUNT(*) as cnt, SUM(ss.duration_periods) as sum_hrs
        FROM scheduled_sessions ss JOIN divisions d ON d.id = ss.division_id
        WHERE ss.version_id = ?
        GROUP BY d.name ORDER BY d.id
    """, (vid,)):
        print(" ", dict(r))

print("\n=== TEACHING REQUIREMENTS WITH PARTIAL COVERAGE IN V3 SE & V4 TE ===")
reqs = conn.execute("""
    SELECT tr.id, d.name as div, s.short_name, tr.session_type, tr.display_faculty_code,
           tr.weekly_hours, tr.target_group_labels, tr.target_group_ids_json, tr.source_type, tr.active
    FROM teaching_requirements tr
    JOIN divisions d ON d.id = tr.division_id
    JOIN subjects s ON s.id = tr.subject_id
    WHERE tr.active = 1 AND tr.is_excluded = 0 AND d.name IN ('SE-A','SE-B','TE-A','TE-B')
    ORDER BY d.name, tr.id
""").fetchall()
import json
v3_cnt = {r['requirement_id']: r['tot'] for r in conn.execute("SELECT requirement_id, SUM(duration_periods) tot FROM scheduled_sessions WHERE version_id=44 GROUP BY requirement_id")}
v4_cnt = {r['requirement_id']: r['tot'] for r in conn.execute("SELECT requirement_id, SUM(duration_periods) tot FROM scheduled_sessions WHERE version_id=45 GROUP BY requirement_id")}
v1_cnt = {r['requirement_id']: r['tot'] for r in conn.execute("SELECT requirement_id, SUM(duration_periods) tot FROM scheduled_sessions WHERE version_id=42 GROUP BY requirement_id")}

for r in reqs:
    gids = json.loads(r['target_group_ids_json'] or '[]')
    exp = r['weekly_hours'] * max(1, len(gids))
    print(f"req={r['id']:2d} {r['div']:4s} {r['short_name']:7s} {r['session_type']:9s} {r['display_faculty_code']:8s} grp={r['target_group_labels']:11s} exp={exp:2d} | V1={v1_cnt.get(r['id'],0):2d} V3={v3_cnt.get(r['id'],0):2d} V4={v4_cnt.get(r['id'],0):2d} src={r['source_type']}")

print("\n=== EXTRA SESSIONS IN V3 (manual blocks?) ===")
for r in conn.execute("""
    SELECT ss.id, d.name as div, s.short_name, ss.session_type, ss.display_faculty_code, pg.name as grp, ss.day_of_week, ss.start_period, ss.duration_periods, ss.requirement_id, ss.room_id, rm.code as room
    FROM scheduled_sessions ss
    JOIN divisions d ON d.id = ss.division_id
    LEFT JOIN subjects s ON s.id = ss.subject_id
    LEFT JOIN practical_groups pg ON pg.id = ss.practical_group_id
    LEFT JOIN rooms rm ON rm.id = ss.room_id
    WHERE ss.version_id = 44
    ORDER BY d.name, ss.day_of_week, ss.start_period
"""):
    print(dict(r))
