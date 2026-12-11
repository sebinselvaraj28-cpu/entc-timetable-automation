"""Copy V1 academic data (a V1 SQLite file) into an EMPTY local V2 database.

Usage: python -m scripts.import_legacy_academic_data v1.db v2.db [--apply]
Without --apply nothing is saved. Existing records are never changed or deleted.
"""
import json
import sqlite3
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import academic as m, schedule, system  # noqa: F401


def run(source: str, target: str, apply: bool) -> None:
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    engine = create_engine(f"sqlite:///{target if apply else ':memory:'}")
    Base.metadata.create_all(engine)

    def rows(table: str):
        return src.execute(f"select * from {table} order by id").fetchall()

    with Session(engine) as db:
        if db.query(m.Faculty).count() or db.query(m.Division).count():
            sys.exit("Target already holds academic data. Nothing changed.")
        issues: list[str] = []
        ids: dict[str, dict[int, int]] = {}

        def add(kind: str, old_id: int, obj) -> None:
            db.add(obj)
            db.flush()
            ids.setdefault(kind, {})[old_id] = obj.id

        v1_term = next(t for t in rows("academic_terms") if t["is_active"])
        term = m.AcademicTerm(name=v1_term["name"], is_active=True)
        db.add(term)
        db.flush()
        for r in rows("rooms"):
            add("room", r["id"], m.Room(code=r["code"], name=r["name"], room_type=r["room_type"], active=bool(r["active"]), notes=r["notes"] or ""))
        for r in rows("faculty"):
            add("fac", r["id"], m.Faculty(code=r["code"], full_name=r["full_name"], color_hex=r["color_hex"] or "#1d4ed8", active=bool(r["active"]), is_external=r["code"] == "NONE"))
        for r in rows("subjects"):
            add("sub", r["id"], m.Subject(code=r["code"], name=r["name"], short_name=r["short_name"], subject_kind=r["subject_kind"], is_compulsory=bool(r["is_compulsory"]), is_archived=bool(r["is_archived"]), batch_scheduling_mode=r["batch_scheduling_mode"]))
        for r in rows("divisions"):
            add("div", r["id"], m.Division(term_id=term.id, name=r["name"], year_level=r["year_level"], home_room_id=ids["room"].get(r["home_classroom_id"])))
        for r in rows("practical_groups"):
            add("grp", r["id"], m.BatchGroup(division_id=ids["div"][r["division_id"]], name=r["name"], group_type=r["group_type"]))
        for r in rows("teaching_requirements"):
            label = f"V1 requirement {r['id']}"
            if r["division_id"] is None:
                issues.append(f"{label}: SKIPPED, no class ({r['session_type']}, {r['display_faculty_code']}, {r['weekly_hours']} h)")
                continue
            if r["faculty_id"] is None:
                issues.append(f"{label}: no faculty assigned")
            if r["secondary_faculty_id"]:
                issues.append(f"{label}: co-taught ({r['display_faculty_code']}); only the first teacher is clash-checked")
            note = [r["verification_status"], r["display_faculty_code"] or ""]
            note += ["PROVISIONAL"] if r["is_provisional"] else []
            db.add(m.AcademicLoad(
                term_id=term.id, division_id=ids["div"][r["division_id"]], subject_id=ids["sub"][r["subject_id"]],
                faculty_id=ids["fac"].get(r["faculty_id"]), session_type=r["session_type"],
                weekly_hours=r["weekly_hours"], block_size=r["session_block_size"],
                group_ids_json=json.dumps([ids["grp"][g] for g in json.loads(r["target_group_ids_json"] or "[]")]),
                is_mandatory=not r["is_supplementary"], active=bool(r["active"] and not r["is_excluded"]),
                notes=" | ".join(note)))
        db.flush()
        for model in (m.Faculty, m.Subject, m.Division, m.BatchGroup, m.Room, m.AcademicLoad):
            print(f"{model.__tablename__}: {db.query(model).count()}")
        print("\n".join(issues))
        if apply:
            db.commit()
        print("SAVED" if apply else "DRY RUN: nothing saved")


if __name__ == "__main__":
    if len(sys.argv) < 3 or "://" in sys.argv[2]:
        sys.exit(__doc__)
    run(sys.argv[1], sys.argv[2], "--apply" in sys.argv)
