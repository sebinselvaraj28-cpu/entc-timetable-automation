import sqlite3
conn = sqlite3.connect('backend/timetable.db')
conn.row_factory = sqlite3.Row

for vid, lbl in [(42, 'V1'), (43, 'V2'), (44, 'V3'), (45, 'V4')]:
    print(f"\n=== {lbl} (id={vid}) PRACTICAL WINDOWS BY DAY/PERIOD/DIV ===")
    rows = conn.execute("""
        SELECT ss.day_of_week, ss.start_period, d.name as div, COUNT(*) as cnt, GROUP_CONCAT(DISTINCT rm.code) as rooms
        FROM scheduled_sessions ss
        JOIN divisions d ON d.id = ss.division_id
        JOIN rooms rm ON rm.id = ss.room_id
        WHERE ss.version_id = ? AND ss.session_type = 'PRACTICAL'
        GROUP BY ss.day_of_week, ss.start_period, d.id
        ORDER BY ss.day_of_week, ss.start_period, d.id
    """, (vid,)).fetchall()
    by_slot = {}
    for r in rows:
        by_slot.setdefault((r['day_of_week'], r['start_period']), []).append(f"{r['div']}({r['cnt']}b:{r['rooms']})")
    for (d, p), items in sorted(by_slot.items()):
        tot_b = sum(int(conn.execute("SELECT COUNT(*) FROM scheduled_sessions WHERE version_id=? AND day_of_week=? AND start_period=? AND session_type='PRACTICAL'", (vid, d, p)).fetchone()[0]) for _ in [1])
        print(f"  D{d} P{p}: {', '.join(items)}")
