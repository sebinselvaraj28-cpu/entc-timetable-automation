import sqlite3, json
conn = sqlite3.connect('backend/timetable.db')
conn.row_factory = sqlite3.Row

print("=== SCHEDULE VERSIONS ===")
for r in conn.execute("SELECT id, version_number, name, status, version_type, is_approved, hard_conflicts_count, total_scheduled_hours FROM schedule_versions ORDER BY id"):
    print(dict(r))

print("\n=== BE TEACHING REQUIREMENTS ===")
for r in conn.execute("""
    SELECT tr.id, d.name as div, s.code, s.short_name, tr.session_type, tr.display_faculty_code,
           tr.weekly_hours, tr.target_group_labels, tr.target_group_ids_json, tr.attribution_status,
           tr.verification_status, tr.is_provisional, tr.is_excluded, tr.active, tr.syllabus_hours, tr.syllabus_diff_flag, tr.syllabus_diff_note
    FROM teaching_requirements tr
    LEFT JOIN divisions d ON d.id = tr.division_id
    LEFT JOIN subjects s ON s.id = tr.subject_id
    WHERE d.name = 'BE' OR s.year_level = 'BE'
    ORDER BY tr.id
"""):
    print(dict(r))

print("\n=== V2 BE SESSIONS ===")
for r in conn.execute("""
    SELECT ss.id, s.short_name, ss.custom_label, ss.session_type, ss.display_faculty_code, pg.name as batch, rm.code as room, ss.day_of_week, ss.start_period, ss.duration_periods, ss.sync_group_id, ss.is_provisional, ss.attribution_status, ss.requirement_id
    FROM scheduled_sessions ss
    JOIN divisions d ON d.id = ss.division_id
    LEFT JOIN subjects s ON s.id = ss.subject_id
    LEFT JOIN practical_groups pg ON pg.id = ss.practical_group_id
    LEFT JOIN rooms rm ON rm.id = ss.room_id
    WHERE ss.version_id = 43 AND d.name = 'BE'
    ORDER BY ss.day_of_week, ss.start_period, ss.id
"""):
    print(dict(r))

print("\n=== V3 SE-A & SE-B sync_groups & P7 ===")
for r in conn.execute("""
    SELECT ss.id, d.name as div, s.short_name, ss.session_type, ss.display_faculty_code, pg.name as batch, rm.code as room, ss.day_of_week, ss.start_period, ss.duration_periods, ss.sync_group_id
    FROM scheduled_sessions ss
    JOIN divisions d ON d.id = ss.division_id
    LEFT JOIN subjects s ON s.id = ss.subject_id
    LEFT JOIN practical_groups pg ON pg.id = ss.practical_group_id
    LEFT JOIN rooms rm ON rm.id = ss.room_id
    WHERE ss.version_id = 44 AND (ss.sync_group_id IS NOT NULL OR ss.start_period = 7 OR s.short_name IN ('MAR', 'ESDL'))
    ORDER BY d.name, ss.day_of_week, ss.start_period, ss.id
"""):
    print(dict(r))

print("\n=== BE PRACTICAL GROUPS ===")
for r in conn.execute("SELECT pg.id, pg.name, pg.group_type, pg.subject_id, s.short_name FROM practical_groups pg JOIN divisions d ON d.id = pg.division_id LEFT JOIN subjects s ON s.id = pg.subject_id WHERE d.name='BE' ORDER BY pg.id"):
    print(dict(r))
