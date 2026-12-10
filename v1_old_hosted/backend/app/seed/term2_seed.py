"""Idempotent Term-II (AY 2026-27) validated departmental dataset seeder."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.academic import (
    AcademicTerm,
    Division,
    Faculty,
    PracticalGroup,
    Room,
    SpecialActivity,
    Subject,
    SubjectRoomPreference,
    TimeSlot,
)
from app.models.loadsheet import (
    DataCorrection,
    LoadSheetRow,
    LoadSheetUpload,
    TeachingRequirement,
)
from app.models.system import AuditLog, SystemSetting, User

DAYS = ["MON", "TUE", "WED", "THU", "FRI"]

BELL_PERIODS = [
    # (period_no, start_time, end_time, duration_minutes, slot_category, can_start_2hr_lab, is_schedulable)
    (1, "08:45", "09:45", 60, "REGULAR", True, True),
    (2, "09:45", "10:45", 60, "REGULAR", False, True),
    (3, "11:30", "12:30", 60, "REGULAR", True, True),
    (4, "12:30", "13:30", 60, "REGULAR", False, True),
    (5, "13:45", "14:45", 60, "REGULAR", True, True),
    (6, "14:45", "15:45", 60, "REGULAR", False, True),
    (7, "15:45", "16:30", 45, "P7_SPECIAL", False, False),
]

P7_DEFAULT_ACTIVITIES = {
    0: "CULTURAL ACTIVITY",
    1: "SPORTS ACTIVITY",
    2: "PRACTICE TEST",
    3: "TG MEET",
    4: "ZERO PERIOD",
}

ROOMS_DATA = [
    ("326", "Classroom 326 (SE-A)", "CLASSROOM", "3rd Floor", "SE-A home classroom; capacity editable in Settings"),
    ("325", "Classroom 325 (SE-B)", "CLASSROOM", "3rd Floor", "SE-B home classroom; capacity editable in Settings"),
    ("331", "Classroom 331 (TE-A)", "CLASSROOM", "3rd Floor", "TE-A home classroom; capacity editable in Settings"),
    ("328", "Classroom 328 (TE-B)", "CLASSROOM", "3rd Floor", "TE-B home classroom; capacity editable in Settings"),
    ("321", "Classroom 321 (BE)", "CLASSROOM", "3rd Floor", "Combined BE home classroom; capacity editable in Settings"),
    ("202", "Lab 202 (Computing / Software)", "LAB", "2nd Floor", "Historical DSA/CC software & cybersecurity lab"),
    ("204", "Lab 204 (Simulation / Project)", "LAB", "2nd Floor", "Historical CLN/ML/CEP simulation & project lab"),
    ("329", "Lab 329 (Communication / Electronics)", "LAB", "3rd Floor", "Historical EC/MIOT/EEA communication & skill lab"),
    ("329A", "Lab 329A (Networking / IoT)", "LAB", "3rd Floor", "Historical CN/MIOT/VLSI networking & IoT lab"),
    ("333", "Lab 333 (Digital / Signals / Comm)", "LAB", "3rd Floor", "Historical DE/RMT/EEA electronics lab"),
    ("333A", "Lab 333A (Microwave / Photonics / Solar)", "LAB", "3rd Floor", "Historical RMT/EEA electronics & solar lab"),
    ("334", "Lab 334 (Embedded / VLSI / IoT)", "LAB", "3rd Floor", "Historical VLSI/MC embedded & hardware lab"),
]

FACULTY_DATA = [
    (1, "DDK", "Ms. D. D. Kulkarni", 2, 10, 12),
    (2, "VMJ", "Dr. V. M. Joshi", 2, 10, 12),
    (3, "KDP", "Mrs. Kranti Patil", 2, 17, 19),
    (4, "TGT", "Mrs. T. G. Thite", 2, 18, 20),
    (5, "DAJ", "Mr. D. A. Jakkan", 2, 16, 18),
    (6, "JDP", "Mrs. J. D. Palkar", 2, 18, 20),
    (7, "CHJ", "Mrs. C. H. Jain", 2, 16, 18),
    (8, "AOV", "Ms. A. O. Vaidya", 2, 16, 18),
    (9, "MS", "Mr. Mahesh Sapte", 2, 18, 20),
    (10, "HN", "Mrs. Hina Naaz", 2, 16, 18),
    (11, "SD", "Supriya Dhoke", 2, 18, 20),
    (12, "PDA", "Mrs. Pranali Awate", 2, 16, 18),
    (13, "RUY", "Mr. Rajesh Yawale", 2, 17, 19),
    (14, "DG", "Ms. Dipali Gupta", 2, 16, 18),
    (15, "PVK", "Mrs. Priyanka Kulloli", 0, 17, 17),
    (16, "PG", "Mrs. Pradhnya Gajgate", 0, 17, 17),
    (17, "PW", "Pawan Waghmare", 0, 17, 17),
]

SUBJECTS_DATA = [
    # code, name, short_name, year_level, category, syl_th, syl_pr, syl_tut, notes
    ("PCC-251-ETC", "Communication Engineering", "COMM", "SE", "COMPULSORY", 3, 2, None, "SPPU SE Sem-IV PCC-251 + PCC-254"),
    ("PCC-252-ETC", "Signals and System", "SS", "SE", "COMPULSORY", 3, 2, None, "SPPU SE Sem-IV PCC-252 + PCC-255 (shared lab in syllabus)"),
    ("PCC-253-ETC", "Control System", "CS", "SE", "COMPULSORY", 3, None, None, "SPPU SE Sem-IV PCC-253"),
    ("MDM-271-ETC", "OOPS", "OOPS", "SE", "COMPULSORY", 3, 2, None, "SPPU SE Sem-IV MDM-271 + PCC-255; SE-B load sheet has 4 TH"),
    ("VSE-281-ETC", "Electronics Skill Development Lab", "ESDL", "SE", "SKILL", None, 2, 1, "SPPU SE Sem-IV VSE-281 (1 Tut + 2 PR)"),
    ("AEC-282-ETC", "Marathi", "MAR", "SE", "COMPULSORY", None, 2, 1, "SPPU SE Sem-IV AEC-282 (1 Tut + 2 PR); SE-A lecture VMJ / PG pending verification"),
    ("EEM-283-ETC", "Entrepreneurship Skill Development", "ESD", "SE", "SKILL", None, 2, 1, "SPPU SE Sem-IV EEM-283 (1 Tut + 2 PR); split SE-A & SE-B"),
    ("OE-2-ETC", "Project Management", "PM", "SE", "ELECTIVE", 2, None, None, "SPPU SE Sem-IV Open Elective-II (2 TH vs 3 TH load-sheet split)"),
    ("VEC-284-ETC", "Environmental Awareness", "EA", "SE", "COMPULSORY", 2, None, None, "SPPU SE Sem-IV VEC-284 (2 TH vs 3 TH load-sheet split)"),
    ("PCC-351-ETC", "Embedded Systems Design", "ESD-TE", "TE", "COMPULSORY", 3, 2, None, "SPPU TE Sem-VI PCC-351 + PCC-353 (3 TH + 2 PR vs 4 TH load sheet)"),
    ("PCC-352-ETC", "Broadband Communication Systems", "BCS", "TE", "COMPULSORY", 3, 2, None, "SPPU TE Sem-VI PCC-352 + PCC-354"),
    ("PEC-361C-ETC", "Network & Cyber Security", "NCS", "TE", "ELECTIVE", 3, 2, None, "SPPU TE Sem-VI PEC-361C + PEC-363 (3 TH vs 4 TH load sheet)"),
    ("PEC-362D-ETC", "Industrial IoT", "IIOT", "TE", "ELECTIVE", 3, 2, None, "SPPU TE Sem-VI PEC-362D + PEC-363; DDK 6 TH split 3+3"),
    ("MDM-371-ETC", "Database Management System", "DBMS", "TE", "COMPULSORY", None, 2, 1, "SPPU TE Sem-VI MDM-371 (1 Tut + 2 PR vs 2 TH + 2 PR load sheet)"),
    ("VSE-372-ETC", "Mini Project", "MP", "TE", "PROJECT", None, 2, None, "SPPU TE Sem-VI VSE-372 Mini-Project"),
    ("DEPT-TE-SOLAR", "Solar & Battery Technology & Maintenance", "SBT", "TE", "SKILL", None, None, None, "Departmental practical course not listed in SPPU TE Sem-VI scheme"),
    ("404191E", "Mobile Computing", "MC", "BE", "ELECTIVE", 3, 2, None, "SPPU BE Sem-VIII 404191(E) + 404196 (3 TH + 2 PR vs 4 TH load sheet)"),
    ("404190", "Fiber Optics Communication", "FOC", "BE", "COMPULSORY", 3, 2, None, "SPPU BE Sem-VIII 404190 + 404195"),
    ("404192D-94", "Digital Marketing & DBM", "DM-DBM", "BE", "ELECTIVE", 5, None, 2, "SPPU BE Sem-VIII 404192(D) (3 TH) + 404194 DBM (2 Tut) combined entry"),
    ("404193", "I&E", "IE", "BE", "COMPULSORY", None, None, 2, "SPPU BE Sem-VIII 404193 Innovation & Entrepreneurship (2 Tut)"),
    ("404197", "Project Phase-II", "PROJ-II", "BE", "PROJECT", None, 10, None, "SPPU BE Sem-VIII 404197 (10 PR vs 2 TH load sheet; provisional 1h scheduled slot)"),
    ("EXT-COMP-IOT", "Comp | IOT (External)", "COMP-IOT", "COMP", "NON_ENTC", None, None, None, "External Computer Dept load excluded from E&TC timetable generation"),
]

# 41 exact rows from Workload photo 1 & Workload photo 2
RAW_LOAD_ROWS = [
    (1, 1, "DDK", "Ms. D. D. Kulkarni", "TE-A", "Industrial IOT", 6, 0, 6, 2, 10, 12),
    (2, 1, "DDK", "Ms. D. D. Kulkarni", "BE-A & B", "Project Phase-II", 2, 0, 2, 2, 10, 12),
    (3, 1, "DDK", "Ms. D. D. Kulkarni", "SE A-3", "Marathi", 0, 2, 2, 2, 10, 12),
    (4, 2, "VMJ", "Dr. V. M. Joshi", "SE-A", "OOPS", 3, 6, 9, 2, 10, 12),
    (5, 2, "VMJ", "Dr. V. M. Joshi", "SE-A", "Marathi (OOPS)", 1, 0, 1, 2, 10, 12),
    (6, 3, "KDP", "Mrs. Kranti Patil", "SE-A", "Control System", 3, 0, 3, 2, 17, 19),
    (7, 3, "KDP", "Mrs. Kranti Patil", "TE-B", "Broadband communication systems", 3, 2, 9, 2, 17, 19),
    (8, 3, "KDP", "Mrs. Kranti Patil", "SE-A1,A2", "Electronics Skill Development Lab", 1, 2, 5, 2, 17, 19),
    (9, 4, "TGT", "Mrs. T. G. Thite", "SE-A", "Signals and System", 3, 2, 9, 2, 18, 20),
    (10, 4, "TGT", "Mrs. T. G. Thite", "SE-B", "Signals and System", 3, 2, 9, 2, 18, 20),
    (11, 5, "DAJ", "Mr. D. A. Jakkan", "BE-A & B", "Mobile Computing", 4, 2, 10, 2, 16, 18),
    (12, 5, "DAJ", "Mr. D. A. Jakkan", "TE-A", "solar & battery Technology and maintance", 0, 6, 6, 2, 16, 18),
    (13, 6, "JDP", "Mrs. J. D. Palkar", "SE-B", "Communication Engineering", 3, 2, 9, 2, 18, 20),
    (14, 6, "JDP", "Mrs. J. D. Palkar", "BE-A & B", "Fiber Optics Communication", 3, 2, 9, 2, 18, 20),
    (15, 7, "CHJ", "Mrs. C. H. Jain", "BE-A & B", "Digital Marketing &DBM", 4, 6, 10, 2, 16, 18),
    (16, 7, "CHJ", "Mrs. C. H. Jain", "SE-A&B", "Project Management", 6, 0, 6, 2, 16, 18),
    (17, 8, "AOV", "Ms. A. O. Vaidya", "SE-A", "Communication Engineering", 3, 2, 9, 2, 16, 18),
    (18, 8, "AOV", "Ms. A. O. Vaidya", "SE B", "Marathi", 1, 2, 7, 2, 16, 18),
    (19, 9, "MS", "Mr. Mahesh Sapte", "TE-A", "Database management System", 2, 2, 8, 2, 18, 20),
    (20, 9, "MS", "Mr. Mahesh Sapte", "TE-B", "Database management System", 2, 2, 8, 2, 18, 20),
    (21, 9, "MS", "Mr. Mahesh Sapte", "TE -B1", "Mini Project", 0, 2, 2, 2, 18, 20),
    (22, 10, "HN", "Mrs. Hina Naaz", "TE-A", "Network& cyber security", 4, 2, 10, 2, 16, 18),
    (23, 10, "HN", "Mrs. Hina Naaz", "TE-B1", "Network& cyber security", 4, 2, 6, 2, 16, 18),
    (24, 11, "SD", "Supriya Dhoke", "TE-A", "Embedded Systems design", 4, 6, 10, 2, 18, 20),
    (25, 11, "SD", "Supriya Dhoke", "TE -A", "Mini Project", 0, 2, 6, 2, 18, 20),
    (26, 11, "SD", "Supriya Dhoke", "TE B-2", "Mini Project", 0, 2, 2, 2, 18, 20),
    (27, 12, "PDA", "Mrs. Pranali Awate", "SE-B", "OOPS", 4, 2, 10, 2, 16, 18),
    (28, 12, "PDA", "Mrs. Pranali Awate", "SE-A3", "Electronics Skill Development Lab", 0, 2, 2, 2, 16, 18),
    (29, 12, "PDA", "Mrs. Pranali Awate", "TE-B2 & B3", "Network& cyber security", 0, 2, 4, 2, 16, 18),
    (30, 13, "RUY", "Mr. Rajesh Yawale", "Comp", "IOT", 4, 0, 4, 2, 17, 19),
    (31, 13, "RUY", "Mr. Rajesh Yawale", "SE-B", "Electronics Skill Development Lab", 1, 2, 7, 2, 17, 19),
    (32, 13, "RUY", "Mr. Rajesh Yawale", "TE-B", "solar & battery Technology and maintance", 0, 2, 6, 2, 17, 19),
    (33, 14, "DG", "Ms. Dipali Gupta", "TE-B", "Embedded Systems design", 4, 2, 10, 2, 16, 18),
    (34, 14, "DG", "Ms. Dipali Gupta", "BE A&B", "I&E", 0, 2, 6, 2, 16, 18),
    (35, 15, "PVK", "Mrs. Priyanka Kulloli", "TE-A", "Broadband communication systems", 3, 2, 9, 0, 17, 17),
    (36, 15, "PVK", "Mrs. Priyanka Kulloli", "SE-A&B", "Environmental Awareness", 6, 0, 6, 0, 17, 17),
    (37, 15, "PVK", "Mrs. Priyanka Kulloli", "TE B-3", "Mini Project", 0, 2, 2, 0, 17, 17),
    (38, 16, "PG", "Mrs. Pradhnya Gajgate", "SE A-1 & A-2", "Marathi", 1, 2, 5, 0, 17, 17),
    (39, 16, "PG", "Mrs. Pradhnya Gajgate", "TE-A&B", "Industrial IOT", 0, 2, 12, 0, 17, 17),
    (40, 17, "PW", "Pawan Waghmare", "SE-B", "Control System", 3, 0, 3, 0, 17, 17),
    (41, 17, "PW", "Pawan Waghmare", "SE-A&B", "Entrepreneurship Skill Development", 2, 2, 14, 0, 17, 17),
]

LAB_SUITABILITY_RULES = [
    # subject_code, [(room_code, rank, note), ...]
    ("MDM-271-ETC", [("202", 1, "Primary programming lab"), ("204", 2, "Secondary computing lab")]),
    ("MDM-371-ETC", [("202", 1, "Primary DBMS computing lab"), ("204", 2, "Secondary software lab")]),
    ("PEC-361C-ETC", [("329A", 1, "Primary networking/CN lab"), ("202", 2, "Cybersecurity computing lab"), ("204", 3, "Overflow software lab")]),
    ("404192D-94", [("202", 1, "Digital Marketing & DBM lab"), ("204", 2, "Secondary computing lab")]),
    ("PCC-352-ETC", [("204", 1, "Broadband/CLN simulation lab"), ("329", 2, "Communication lab"), ("333", 3, "RF/Photonics lab")]),
    ("VSE-372-ETC", [("204", 1, "Mini Project & CEP lab"), ("329A", 2, "Project hardware/IoT lab"), ("334", 3, "Embedded project lab")]),
    ("404193", [("204", 1, "I&E project/tutorial lab"), ("202", 2, "Computing tutorial lab")]),
    ("PCC-251-ETC", [("329", 1, "Primary EC communication lab"), ("333", 2, "Secondary comm lab"), ("329A", 3, "Overflow electronics lab")]),
    ("PCC-252-ETC", [("329", 1, "Signals & Systems lab"), ("333", 2, "Electronics/DSP lab"), ("204", 3, "MATLAB/simulation lab")]),
    ("AEC-282-ETC", [("329", 1, "Language/activity lab"), ("204", 2, "Seminar/language lab"), ("333", 3, "Secondary lab")]),
    ("VSE-281-ETC", [("333", 1, "Basic electronics skill lab"), ("333A", 2, "Electronics workbench lab"), ("329", 3, "Electronics lab"), ("334", 4, "Hardware lab")]),
    ("EEM-283-ETC", [("329", 1, "Entrepreneurship skill lab"), ("204", 2, "Workshop/CEP lab"), ("333", 3, "Secondary skill lab"), ("333A", 4, "Overflow lab")]),
    ("PEC-362D-ETC", [("329A", 1, "Primary IoT lab (historical MIOT)"), ("329", 2, "Secondary IoT lab"), ("334", 3, "Embedded IoT lab")]),
    ("404191E", [("329A", 1, "Mobile Computing / CN lab"), ("334", 2, "Embedded/MC lab"), ("202", 3, "Software lab")]),
    ("PCC-351-ETC", [("334", 1, "Primary Embedded / Microcontroller lab"), ("329A", 2, "Secondary embedded lab"), ("333A", 3, "Hardware bench lab")]),
    ("404190", [("333", 1, "Fiber Optics & RMT lab"), ("333A", 2, "Photonics & Microwave lab"), ("329", 3, "Communication lab")]),
    ("DEPT-TE-SOLAR", [("333A", 1, "Solar & Battery hardware lab"), ("333", 2, "Power/Electronics lab"), ("329", 3, "Secondary lab")]),
]


def seed_term2_data(db: Session) -> dict:
    """Populate the complete Term-II AY 2026-27 database if not already present."""
    existing_term = db.query(AcademicTerm).filter(AcademicTerm.name == "2026-27 Term-II").first()
    if existing_term:
        return {"status": "already_seeded", "term_id": existing_term.id}

    term = AcademicTerm(
        name="2026-27 Term-II",
        academic_year="2026-27",
        semester_type="EVEN",
        is_active=True,
        notes=(
            "Department of Electronics & Telecommunication (E&TC), KJEI TAE Pune. "
            "Validated Term-II dataset with immutable load-sheet records and approved corrections."
        ),
    )
    db.add(term)
    db.flush()

    # 1. Rooms (capacities explicitly null unless entered in Settings)
    rooms: dict[str, Room] = {}
    for code, name, room_type, floor, notes in ROOMS_DATA:
        room = Room(code=code, name=name, room_type=room_type, capacity=None, floor=floor, active=True, notes=notes)
        db.add(room)
        rooms[code] = room
    db.flush()

    # 2. Five Divisions
    divisions_meta = [
        ("SE-A", "SE", None, "326", False),
        ("SE-B", "SE", None, "325", False),
        ("TE-A", "TE", None, "331", False),
        ("TE-B", "TE", None, "328", False),
        ("BE", "BE", 114, "321", True),
    ]
    divisions: dict[str, Division] = {}
    for name, year_level, count, room_code, is_combined in divisions_meta:
        div = Division(
            term_id=term.id,
            name=name,
            year_level=year_level,
            student_count=count,
            home_classroom_id=rooms[room_code].id,
            is_combined=is_combined,
            active=True,
        )
        db.add(div)
        divisions[name] = div
    db.flush()

    # 3. Faculty (17)
    faculty_map: dict[str, Faculty] = {}
    for sr_no, code, full_name, proj_sem, teach, total in FACULTY_DATA:
        fac = Faculty(
            term_id=term.id,
            sr_no=sr_no,
            code=code,
            full_name=full_name,
            max_weekly_hours=None,
            project_seminar_hours=proj_sem,
            reported_teaching_hours=teach,
            reported_total_hours=total,
            active=True,
        )
        db.add(fac)
        faculty_map[code] = fac
    db.flush()

    # 4. Subjects (22)
    subjects: dict[str, Subject] = {}
    for code, name, short_name, year_level, category, syl_th, syl_pr, syl_tut, notes in SUBJECTS_DATA:
        subj = Subject(
            term_id=term.id,
            code=code,
            name=name,
            short_name=short_name,
            year_level=year_level,
            category=category,
            syllabus_th_hours=syl_th,
            syllabus_pr_hours=syl_pr,
            syllabus_tut_hours=syl_tut,
            notes=notes,
        )
        db.add(subj)
        subjects[code] = subj
    db.flush()

    # 5. Practical Groups (12 fixed SE/TE batches + 4 provisional BE operational groups)
    groups: dict[str, PracticalGroup] = {}
    for div_name, prefix in [("SE-A", "SA"), ("SE-B", "SB"), ("TE-A", "TA"), ("TE-B", "TB")]:
        for idx in (1, 2, 3):
            gname = f"{prefix}{idx}"
            grp = PracticalGroup(
                term_id=term.id,
                division_id=divisions[div_name].id,
                name=gname,
                group_type="FIXED_BATCH",
                subject_id=None,
                student_count=None,
                is_provisional=False,
                notes=f"Fixed {div_name} practical batch {gname}",
            )
            db.add(grp)
            groups[gname] = grp

    be_op_groups = [
        ("BE-MC-G1", "404191E", "Initial provisional BE operational practical group for Mobile Computing (editable)"),
        ("BE-FO-G1", "404190", "Initial provisional BE operational practical group for Fiber Optics (editable)"),
        ("BE-DM-G1", "404192D-94", "Initial provisional BE operational practical/tutorial group for Digital Marketing & DBM (editable)"),
        ("BE-IE-G1", "404193", "Initial provisional BE operational practical/tutorial group for I&E (editable)"),
    ]
    for gname, subj_code, notes in be_op_groups:
        grp = PracticalGroup(
            term_id=term.id,
            division_id=divisions["BE"].id,
            name=gname,
            group_type="OPERATIONAL_GROUP",
            subject_id=subjects[subj_code].id,
            student_count=None,
            is_provisional=True,
            notes=notes,
        )
        db.add(grp)
        groups[gname] = grp
    db.flush()

    # 6. Time Slots (Mon-Fri, P1-P7) and Historical P7 Special Activities
    time_slots: dict[tuple[int, int], TimeSlot] = {}
    for day_idx, day_name in enumerate(DAYS):
        for period_no, st, et, dur, cat, can_2hr, schedulable in BELL_PERIODS:
            ts = TimeSlot(
                term_id=term.id,
                day_of_week=day_idx,
                day_name=day_name,
                period_no=period_no,
                start_time=st,
                end_time=et,
                duration_minutes=dur,
                slot_category=cat,
                can_start_2hr_lab=can_2hr,
                is_schedulable=schedulable,
            )
            db.add(ts)
            time_slots[(day_idx, period_no)] = ts
    db.flush()

    for day_idx, title in P7_DEFAULT_ACTIVITIES.items():
        p7_slot = time_slots[(day_idx, 7)]
        for div in divisions.values():
            db.add(
                SpecialActivity(
                    term_id=term.id,
                    division_id=div.id,
                    time_slot_id=p7_slot.id,
                    title=title,
                    editable_in_settings=True,
                    notes="Historical P7 (15:45-16:30, 45 min) fixed departmental activity outside generation scope.",
                )
            )

    # 7. Subject-Room Preferences (Learned Historical Suitability)
    for subj_code, room_ranks in LAB_SUITABILITY_RULES:
        subj = subjects[subj_code]
        for rcode, rank, note in room_ranks:
            db.add(
                SubjectRoomPreference(
                    term_id=term.id,
                    subject_id=subj.id,
                    subject_keyword=subj.name,
                    room_id=rooms[rcode].id,
                    priority_rank=rank,
                    is_required=(rank == 1),
                    source="HISTORICAL",
                    notes=note,
                )
            )

    # 8. Immutable LoadSheetUpload + 41 LoadSheetRows
    upload = LoadSheetUpload(
        term_id=term.id,
        filename="Workload photo 1.jpeg + workload photo 2.jpeg (Term-II)",
        uploaded_by="admin",
        source_type="SEED_PHOTO",
        status="APPLIED",
        row_count=len(RAW_LOAD_ROWS),
        raw_summary_json=json.dumps(
            {
                "faculty_count": 17,
                "row_count": 41,
                "teaching_load_total": 273,
                "project_seminar_total": 28,
                "grand_total": 301,
                "student_counts": {"SE": 149, "TE": 145, "BE": 114, "TOTAL": 408},
            }
        ),
        notes="Immutable verified transcription of AY 2026-27 Term-II departmental faculty workload sheets.",
    )
    db.add(upload)
    db.flush()

    raw_rows: dict[int, LoadSheetRow] = {}
    for idx, sr, code, fname, div_txt, subj_txt, th, pr, tot, psem, tload, gtot in RAW_LOAD_ROWS:
        row = LoadSheetRow(
            upload_id=upload.id,
            term_id=term.id,
            row_index=idx,
            sr_no=sr,
            faculty_id=faculty_map[code].id,
            raw_faculty_name=fname,
            raw_faculty_code=code,
            raw_division_text=div_txt,
            raw_subject_name=subj_txt,
            raw_th_hours=th,
            raw_pr_hours=pr,
            raw_total_hours=tot,
            raw_proj_sem_hours=psem,
            raw_teaching_load=tload,
            raw_grand_total=gtot,
            is_immutable=True,
        )
        db.add(row)
        raw_rows[idx] = row
    db.flush()

    # 9. Explicit DataCorrection Records
    now_utc = datetime.now(timezone.utc)
    corr_iiot = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[1].id,
        correction_type="SPLIT_DIVISION",
        title="TE Industrial IoT Theory Split (TE-A: 3h, TE-B: 3h)",
        description="Split Ms. D. D. Kulkarni's raw TE-A Industrial IOT TH=6 into TE-A (3 TH) and TE-B (3 TH).",
        raw_summary="DDK | TE-A | Industrial IOT | TH=6",
        interpreted_summary="TE-A Industrial IoT TH=3; TE-B Industrial IoT TH=3",
        status="APPROVED",
        approved_by="hod",
        approved_at=now_utc,
    )
    corr_proj2 = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[2].id,
        correction_type="PROVISIONAL_HOURS",
        title="BE Project Phase-II Provisional 1h Slot",
        description="Schedule 1h provisional Project Phase-II session for BE while preserving raw TH=2 and syllabus PR=10 flag.",
        raw_summary="DDK | BE-A & B | Project Phase-II | TH=2",
        interpreted_summary="BE Project Phase-II provisional 1h scheduled slot (editable)",
        status="PENDING_VERIFICATION",
    )
    corr_marathi = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[5].id,
        correction_type="FACULTY_ATTRIBUTION",
        title="SE-A Marathi Theory Provisional Attribution (VMJ / PG)",
        description="Single 1h whole-class lecture for SE-A displayed provisionally as VMJ / PG, blocking both faculty until verified; PG raw TH=1 suppressed from duplicate lecture.",
        raw_summary="VMJ row5 TH=1 + PG row38 TH=1",
        interpreted_summary="Single SE-A Marathi 1h lecture attributed to VMJ / PG; PG handles SA1,SA2 PR; DDK handles SA3 PR",
        status="PENDING_VERIFICATION",
    )
    corr_pm = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[16].id,
        correction_type="SEPARATE_SHARED",
        title="Project Management Split SE-A & SE-B (3h + 3h)",
        description="Divide Mrs. C. H. Jain's SE-A&B Project Management TH=6 into separate non-combined sessions: SE-A (3 TH) and SE-B (3 TH).",
        raw_summary="CHJ | SE-A&B | Project Management | TH=6",
        interpreted_summary="SE-A Project Management TH=3; SE-B Project Management TH=3 (separate slots)",
        status="APPROVED",
        approved_by="hod",
        approved_at=now_utc,
    )
    corr_ea = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[36].id,
        correction_type="SEPARATE_SHARED",
        title="Environmental Awareness Split SE-A & SE-B (3h + 3h)",
        description="Divide Mrs. Priyanka Kulloli's SE-A&B Environmental Awareness TH=6 into separate non-combined sessions: SE-A (3 TH) and SE-B (3 TH).",
        raw_summary="PVK | SE-A&B | Environmental Awareness | TH=6",
        interpreted_summary="SE-A Environmental Awareness TH=3; SE-B Environmental Awareness TH=3 (separate slots)",
        status="APPROVED",
        approved_by="hod",
        approved_at=now_utc,
    )
    corr_esd = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[41].id,
        correction_type="SEPARATE_SHARED",
        title="Entrepreneurship Skill Dev Split SE-A & SE-B",
        description="Divide Mr. Pawan Waghmare's SE-A&B ESD into separate SE-A (1 Tut + 2 PR×3) and SE-B (1 Tut + 2 PR×3) allocations.",
        raw_summary="PW | SE-A&B | ESD | TH=2, PR=2, Tot=14",
        interpreted_summary="SE-A (1 Tut + SA1..3 PR) & SE-B (1 Tut + SB1..3 PR)",
        status="APPROVED",
        approved_by="hod",
        approved_at=now_utc,
    )
    corr_comp_iot = DataCorrection(
        term_id=term.id,
        load_row_id=raw_rows[30].id,
        correction_type="EXCLUDE_EXTERNAL",
        title="Exclude Comp | IOT (Mr. Rajesh Yawale)",
        description="Exclude external Computer Dept IOT (4 TH) from E&TC timetable generation and capacity while keeping raw load row intact.",
        raw_summary="RUY | Comp | IOT | TH=4",
        interpreted_summary="EXCLUDED from E&TC generation & capacity",
        status="APPROVED",
        approved_by="hod",
        approved_at=now_utc,
    )
    for c in [corr_iiot, corr_proj2, corr_marathi, corr_pm, corr_ea, corr_esd, corr_comp_iot]:
        db.add(c)
    db.flush()

    def add_req(
        row_idx: int,
        faculty_code: str,
        subj_code: str,
        div_name: str | None,
        session_type: str,
        weekly_hours: int,
        block_size: int,
        group_names: list[str] | None = None,
        priority_tier: int = 1,
        syl_hours: int | None = None,
        diff_flag: bool = False,
        diff_note: str = "",
        secondary_code: str | None = None,
        display_fac: str | None = None,
        attribution_status: str = "CONFIRMED",
        correction: DataCorrection | None = None,
        is_excluded: bool = False,
        is_provisional: bool = False,
        workload_hours_override: int | None = None,
        notes: str = "",
    ) -> None:
        gnames = group_names or []
        gids = [groups[g].id for g in gnames]
        labels = ",".join(gnames) if gnames else "ALL"
        sessions_per_week = 0 if is_excluded else max(1, weekly_hours // block_size)
        wl_hours = (
            workload_hours_override
            if workload_hours_override is not None
            else (0 if is_excluded else (weekly_hours * max(1, len(gids)) if session_type == "PRACTICAL" and gids else weekly_hours))
        )
        db.add(
            TeachingRequirement(
                term_id=term.id,
                load_row_id=raw_rows[row_idx].id,
                correction_id=correction.id if correction else None,
                faculty_id=faculty_map[faculty_code].id,
                secondary_faculty_id=faculty_map[secondary_code].id if secondary_code else None,
                display_faculty_code=display_fac or faculty_code,
                attribution_status=attribution_status,
                subject_id=subjects[subj_code].id,
                division_id=divisions[div_name].id if div_name else None,
                session_type=session_type,
                target_group_ids_json=json.dumps(gids),
                target_group_labels=labels,
                weekly_hours=weekly_hours,
                session_block_size=block_size,
                sessions_per_week=sessions_per_week,
                faculty_workload_hours=wl_hours,
                priority_tier=priority_tier,
                syllabus_hours=syl_hours,
                syllabus_diff_flag=diff_flag,
                syllabus_diff_note=diff_note,
                is_excluded=is_excluded,
                is_provisional=is_provisional,
                active=not is_excluded,
                notes=notes,
            )
        )

    # 10. Normalized TeachingRequirements across all 41 rows
    # Row 1: DDK TE-A&B Industrial IoT split 3+3
    add_req(1, "DDK", "PEC-362D-ETC", "TE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3, correction=corr_iiot, notes="Split from TE-A raw TH=6")
    add_req(1, "DDK", "PEC-362D-ETC", "TE-B", "THEORY", 3, 1, priority_tier=1, syl_hours=3, correction=corr_iiot, notes="Split from TE-A raw TH=6")
    # Row 2: DDK BE Project Phase-II (provisional 1h)
    add_req(2, "DDK", "404197", "BE", "PROJECT", 1, 1, priority_tier=2, syl_hours=10, diff_flag=True, diff_note="Raw TH=2 vs Syllabus 10 PR; provisional 1h scheduled slot", attribution_status="PROVISIONAL", correction=corr_proj2, is_provisional=True)
    # Row 3: DDK SE-A3 Marathi PR
    add_req(3, "DDK", "AEC-282-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA3"], priority_tier=1, syl_hours=2)

    # Row 4: VMJ SE-A OOPS
    add_req(4, "VMJ", "MDM-271-ETC", "SE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(4, "VMJ", "MDM-271-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2", "SA3"], priority_tier=1, syl_hours=2, diff_flag=True, diff_note="Separate 2h OOP lab vs shared PCC-255 in syllabus")
    # Row 5: VMJ SE-A Marathi Theory (provisional VMJ / PG)
    add_req(5, "VMJ", "AEC-282-ETC", "SE-A", "THEORY", 1, 1, priority_tier=1, syl_hours=1, secondary_code="PG", display_fac="VMJ / PG", attribution_status="PENDING_VERIFICATION", correction=corr_marathi, is_provisional=True, diff_flag=True, diff_note="Provisional attribution VMJ / PG pending verification; blocks both faculty")

    # Row 6-8: KDP
    add_req(6, "KDP", "PCC-253-ETC", "SE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(7, "KDP", "PCC-352-ETC", "TE-B", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(7, "KDP", "PCC-352-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1", "TB2", "TB3"], priority_tier=1, syl_hours=2)
    add_req(8, "KDP", "VSE-281-ETC", "SE-A", "TUTORIAL", 1, 1, priority_tier=1, syl_hours=1)
    add_req(8, "KDP", "VSE-281-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2"], priority_tier=1, syl_hours=2)

    # Row 9-10: TGT
    add_req(9, "TGT", "PCC-252-ETC", "SE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(9, "TGT", "PCC-252-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2", "SA3"], priority_tier=1, syl_hours=2, diff_flag=True, diff_note="Separate 2h S&S lab vs shared PCC-255 in syllabus")
    add_req(10, "TGT", "PCC-252-ETC", "SE-B", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(10, "TGT", "PCC-252-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2, diff_flag=True, diff_note="Separate 2h S&S lab vs shared PCC-255 in syllabus")

    # Row 11-12: DAJ
    add_req(11, "DAJ", "404191E", "BE", "THEORY", 4, 1, priority_tier=2, syl_hours=3, diff_flag=True, diff_note="Load sheet TH=4 vs SPPU 404191(E) TH=3")
    add_req(11, "DAJ", "404191E", "BE", "PRACTICAL", 2, 2, ["BE-MC-G1"], priority_tier=2, syl_hours=2, attribution_status="PROVISIONAL", is_provisional=True, diff_flag=True, diff_note="Provisional 1 operational BE group BE-MC-G1 (raw load total assumes 3 batches=6h)")
    add_req(12, "DAJ", "DEPT-TE-SOLAR", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=None, diff_flag=True, diff_note="Departmental practical not listed in SPPU TE Sem-VI scheme")

    # Row 13-14: JDP
    add_req(13, "JDP", "PCC-251-ETC", "SE-B", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(13, "JDP", "PCC-251-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2)
    add_req(14, "JDP", "404190", "BE", "THEORY", 3, 1, priority_tier=2, syl_hours=3)
    add_req(14, "JDP", "404190", "BE", "PRACTICAL", 2, 2, ["BE-FO-G1"], priority_tier=2, syl_hours=2, attribution_status="PROVISIONAL", is_provisional=True, diff_flag=True, diff_note="Provisional 1 operational BE group BE-FO-G1 (editable)")

    # Row 15-16: CHJ
    add_req(15, "CHJ", "404192D-94", "BE", "THEORY", 4, 1, priority_tier=2, syl_hours=5, diff_flag=True, diff_note="Combined Elective-6 (3 TH) + DBM (2 Tut) = 5h syllabus vs 4 TH load sheet")
    add_req(15, "CHJ", "404192D-94", "BE", "PRACTICAL", 2, 2, ["BE-DM-G1"], priority_tier=2, syl_hours=2, attribution_status="PROVISIONAL", is_provisional=True, diff_flag=True, diff_note="Provisional 1 operational BE group BE-DM-G1 (raw PR=6)")
    add_req(16, "CHJ", "OE-2-ETC", "SE-A", "THEORY", 3, 1, priority_tier=2, syl_hours=2, diff_flag=True, diff_note="Split from SE-A&B TH=6; load 3 TH vs syllabus 2 TH (+1h Tier 3 excess)", correction=corr_pm)
    add_req(16, "CHJ", "OE-2-ETC", "SE-B", "THEORY", 3, 1, priority_tier=2, syl_hours=2, diff_flag=True, diff_note="Split from SE-A&B TH=6; load 3 TH vs syllabus 2 TH (+1h Tier 3 excess)", correction=corr_pm)

    # Row 17-18: AOV
    add_req(17, "AOV", "PCC-251-ETC", "SE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(17, "AOV", "PCC-251-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2", "SA3"], priority_tier=1, syl_hours=2)
    add_req(18, "AOV", "AEC-282-ETC", "SE-B", "THEORY", 1, 1, priority_tier=1, syl_hours=1)
    add_req(18, "AOV", "AEC-282-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2)

    # Row 19-21: MS
    add_req(19, "MS", "MDM-371-ETC", "TE-A", "THEORY", 2, 1, priority_tier=1, syl_hours=1, diff_flag=True, diff_note="Load TH=2 vs syllabus 1 Tut")
    add_req(19, "MS", "MDM-371-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(20, "MS", "MDM-371-ETC", "TE-B", "THEORY", 2, 1, priority_tier=1, syl_hours=1, diff_flag=True, diff_note="Load TH=2 vs syllabus 1 Tut")
    add_req(20, "MS", "MDM-371-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1", "TB2", "TB3"], priority_tier=1, syl_hours=2)
    add_req(21, "MS", "VSE-372-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1"], priority_tier=1, syl_hours=2)

    # Row 22-23: HN
    add_req(22, "HN", "PEC-361C-ETC", "TE-A", "THEORY", 4, 1, priority_tier=1, syl_hours=3, diff_flag=True, diff_note="Load TH=4 vs syllabus 3 TH")
    add_req(22, "HN", "PEC-361C-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(23, "HN", "PEC-361C-ETC", "TE-B", "THEORY", 4, 1, priority_tier=1, syl_hours=3, diff_flag=True, diff_note="Load TH=4 vs syllabus 3 TH")
    add_req(23, "HN", "PEC-361C-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1"], priority_tier=1, syl_hours=2)

    # Row 24-26: SD
    add_req(24, "SD", "PCC-351-ETC", "TE-A", "THEORY", 4, 1, priority_tier=1, syl_hours=3, diff_flag=True, diff_note="Load TH=4 vs syllabus 3 TH")
    add_req(24, "SD", "PCC-351-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(25, "SD", "VSE-372-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(26, "SD", "VSE-372-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB2"], priority_tier=1, syl_hours=2)

    # Row 27-29: PDA
    add_req(27, "PDA", "MDM-271-ETC", "SE-B", "THEORY", 4, 1, priority_tier=1, syl_hours=3, diff_flag=True, diff_note="Load SE-B OOPS TH=4 vs syllabus 3 TH (+1h Tier 3 excess)")
    add_req(27, "PDA", "MDM-271-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2, diff_flag=True, diff_note="Separate 2h OOP lab vs shared PCC-255 in syllabus")
    add_req(28, "PDA", "VSE-281-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA3"], priority_tier=1, syl_hours=2)
    add_req(29, "PDA", "PEC-361C-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB2", "TB3"], priority_tier=1, syl_hours=2)

    # Row 30-32: RUY
    add_req(30, "RUY", "EXT-COMP-IOT", None, "THEORY", 4, 1, priority_tier=3, attribution_status="EXCLUDED", correction=corr_comp_iot, is_excluded=True, workload_hours_override=0, notes="External Computer Dept allocation excluded from E&TC timetable & capacity")
    add_req(31, "RUY", "VSE-281-ETC", "SE-B", "TUTORIAL", 1, 1, priority_tier=1, syl_hours=1)
    add_req(31, "RUY", "VSE-281-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2)
    add_req(32, "RUY", "DEPT-TE-SOLAR", "TE-B", "PRACTICAL", 2, 2, ["TB1", "TB2", "TB3"], priority_tier=1, syl_hours=None, diff_flag=True, diff_note="Departmental practical not listed in SPPU TE Sem-VI scheme")

    # Row 33-34: DG
    add_req(33, "DG", "PCC-351-ETC", "TE-B", "THEORY", 4, 1, priority_tier=1, syl_hours=3, diff_flag=True, diff_note="Load TH=4 vs syllabus 3 TH")
    add_req(33, "DG", "PCC-351-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1", "TB2", "TB3"], priority_tier=1, syl_hours=2)
    add_req(34, "DG", "404193", "BE", "PRACTICAL", 2, 2, ["BE-IE-G1"], priority_tier=2, syl_hours=2, attribution_status="PROVISIONAL", is_provisional=True, diff_flag=True, diff_note="Provisional 1 operational BE group BE-IE-G1 (raw PR=6)")

    # Row 35-37: PVK
    add_req(35, "PVK", "PCC-352-ETC", "TE-A", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(35, "PVK", "PCC-352-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(36, "PVK", "VEC-284-ETC", "SE-A", "THEORY", 3, 1, priority_tier=2, syl_hours=2, diff_flag=True, diff_note="Split from SE-A&B TH=6; load 3 TH vs syllabus 2 TH (+1h Tier 3 excess)", correction=corr_ea)
    add_req(36, "PVK", "VEC-284-ETC", "SE-B", "THEORY", 3, 1, priority_tier=2, syl_hours=2, diff_flag=True, diff_note="Split from SE-A&B TH=6; load 3 TH vs syllabus 2 TH (+1h Tier 3 excess)", correction=corr_ea)
    add_req(37, "PVK", "VSE-372-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB3"], priority_tier=1, syl_hours=2)

    # Row 38-39: PG (Note Row 38 raw TH=1 suppressed via corr_marathi; PR SA1,SA2 retained)
    add_req(38, "PG", "AEC-282-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2"], priority_tier=1, syl_hours=2, correction=corr_marathi, notes="PG handles SA1,SA2 practicals; single SE-A Marathi theory lecture is VMJ / PG")
    add_req(39, "PG", "PEC-362D-ETC", "TE-A", "PRACTICAL", 2, 2, ["TA1", "TA2", "TA3"], priority_tier=1, syl_hours=2)
    add_req(39, "PG", "PEC-362D-ETC", "TE-B", "PRACTICAL", 2, 2, ["TB1", "TB2", "TB3"], priority_tier=1, syl_hours=2)

    # Row 40-41: PW
    add_req(40, "PW", "PCC-253-ETC", "SE-B", "THEORY", 3, 1, priority_tier=1, syl_hours=3)
    add_req(41, "PW", "EEM-283-ETC", "SE-A", "TUTORIAL", 1, 1, priority_tier=1, syl_hours=1, correction=corr_esd)
    add_req(41, "PW", "EEM-283-ETC", "SE-A", "PRACTICAL", 2, 2, ["SA1", "SA2", "SA3"], priority_tier=1, syl_hours=2, correction=corr_esd)
    add_req(41, "PW", "EEM-283-ETC", "SE-B", "TUTORIAL", 1, 1, priority_tier=1, syl_hours=1, correction=corr_esd)
    add_req(41, "PW", "EEM-283-ETC", "SE-B", "PRACTICAL", 2, 2, ["SB1", "SB2", "SB3"], priority_tier=1, syl_hours=2, correction=corr_esd)

    # 11. Users (ADMIN-only login enabled; non-admin roles disabled for workspace access)
    default_users = [
        ("admin", "Department Administrator", "admin123", "ADMIN", None),
    ]
    for uname, full_name, pwd, role, fid in default_users:
        if not db.query(User).filter(User.username == uname).first():
            db.add(
                User(
                    username=uname,
                    full_name=full_name,
                    password_hash=hash_password(pwd),
                    role=role,
                    faculty_id=fid,
                    active=True,
                )
            )

    # 12. System Settings & Audit Log
    settings_seed = [
        ("p7_outside_generation_scope", json.dumps({"enabled": True, "duration_minutes": 45, "slot": "15:45-16:30"}), "P7 is fixed outside generation scope"),
        ("theory_rooms_only", json.dumps({"enabled": True}), "Theory sessions must use CLASSROOM rooms only"),
        ("solver_defaults", json.dumps({"random_seed": 42, "max_time_seconds": 30, "parallel_be_groups_only": False}), "Default OR-Tools CP-SAT parameters"),
    ]
    for key, val, desc in settings_seed:
        if not db.query(SystemSetting).filter(SystemSetting.key == key).first():
            db.add(SystemSetting(key=key, value_json=val, description=desc))

    db.add(
        AuditLog(
            term_id=term.id,
            actor_username="system",
            actor_role="ADMIN",
            action="SEED_TERM2_DATASET",
            entity_type="AcademicTerm",
            entity_id=str(term.id),
            details_json=json.dumps({"rows": 41, "faculty": 17, "divisions": 5, "rooms": 12}),
        )
    )
    db.commit()
    return {"status": "seeded", "term_id": term.id}
