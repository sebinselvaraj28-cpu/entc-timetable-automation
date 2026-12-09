import sqlite3, json
conn = sqlite3.connect('backend/timetable.db')
conn.row_factory = sqlite3.Row

print("=== SUBJECTS SE/TE/BE ===")
for r in conn.execute("SELECT id, code, short_name, name, year_level, batch_scheduling_mode FROM subjects ORDER BY id"):
    print(dict(r))

print("\n=== ACTIVE REQS SE/TE ===")
for r in conn.execute("""
    SELECT tr.id, d.name as div, s.short_name, tr.session_type, tr.display_faculty_code, tr.weekly_hours, tr.target_group_labels, tr.target_group_ids_json
    FROM teaching_requirements tr
    JOIN divisions d ON d.id = tr.division_id
    JOIN subjects s ON s.id = tr.subject_id
    WHERE tr.active = 1 AND d.name IN ('SE-A','SE-B','TE-A','TE-B')
    ORDER BY d.name, tr.id
"""):
    print(dict(r))

print("\n=== SE-A / SE-B vs BE CONFLICTING SLOTS (V3 vs V2) ===")
v3_se = conn.execute("""
    SELECT ss.id, d.name as div, s.short_name, ss.session_type, ss.faculty_id, ss.display_faculty_code, pg.name as batch, rm.code as room, ss.room_id, ss.day_of_week, ss.start_period, ss.duration_periods, ss.requirement_id, ss.subject_id
    FROM scheduled_sessions ss
    JOIN divisions d ON d.id = ss.division_id
    LEFT JOIN subjects s ON s.id = ss.subject_id
    LEFT JOIN practical_groups pg ON pg.id = ss.practical_group_id
    LEFT JOIN rooms rm ON rm.id = ss.room_id
    WHERE ss.version_id = 44 AND d.name IN ('SE-A','SE-B')
    ORDER BY d.name, ss.day_of_week, ss.start_period
""").fetchall()

v2_be = conn.execute("""
    SELECT ss.id, d.name as div, s.short_name, ss.session_type, ss.faculty_id, ss.display_faculty_code, pg.name as batch, rm.code as room, ss.room_id, ss.day_of_week, ss.start_period, ss.duration_periods, ss.requirement_id, ss.subject_id
    FROM scheduled_sessions ss
    JOIN divisions d ON d.id = ss.division_id
    LEFT JOIN subjects s ON s.id = ss.subject_id
    LEFT JOIN practical_groups pg ON pg.id = ss.practical_group_id
    LEFT JOIN rooms rm ON rm.id = ss.room_id
    WHERE ss.version_id = 43 AND d.name = 'BE'
    ORDER BY ss.day_of_week, ss.start_period
""").fetchall()

print(f"V3 SE count: {len(v3_se)}, V2 BE count: {len(v2_be)}")
for se in v3_se:
    se_ps = set(range(se['start_period'], se['start_period'] + se['duration_periods']))
    for be in v2_be:
        be_ps = set(range(be['start_period'], be['start_period'] + be['duration_periods']))
        if se['day_of_week'] == be['day_of_week'] and (se_ps & be_ps):
            if se['faculty_id'] and se['faculty_id'] == be['faculty_id']:
                print("FAC CLASH:", dict(se), "VS", dict(be))
            if se['room_id'] == be['room_id']:
                print("ROOM CLASH:", dict(se), "VS", dict(be))

print("\n=== CHECK WHICH SE SESSIONS ARE LOCKED/FREE IN SE-B ===")
for se in v3_se:
    if se['div'] == 'SE-B' and se['session_type'] != 'PRACTICAL':
        print(f"SE-B TH: D{se['day_of_week']} P{se['start_period']} {se['short_name']} ({se['display_faculty_code']}) id={se['id']}")
