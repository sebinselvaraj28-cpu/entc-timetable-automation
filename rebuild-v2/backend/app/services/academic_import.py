"""Idempotent, non-destructive import of the verified academic dataset into V2.

Rules:
- Never deletes or overwrites an existing record; differences are reported as conflicts.
- Dry-run executes the full import inside a transaction and rolls it back.
- Every raw load-sheet row is preserved; interpretations are kept as DataCorrection records.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models.academic import AcademicLoad, AcademicTerm, BatchGroup, Division, Faculty, Room, Subject
from app.models.loadsheet import DataCorrection, LoadSheetRow, LoadSheetUpload
from app.models.system import AuditLog

DATASET_PATH = Path(__file__).resolve().parents[1] / "data" / "term2_verified_dataset.json"
TERM_NAME = "2026-27 Term-II"
PLACEHOLDER_TERM_NAME = "Current Academic Term"
UPLOAD_FILENAME = "Workload photo 1.jpeg + workload photo 2.jpeg (Term-II)"
INDEPENDENT_SUBJECTS = {"AEC-282-ETC", "VSE-281-ETC"}  # Marathi, ESDL: batches scheduled independently
FACULTY_COLORS = ["#2563EB", "#7C3AED", "#059669", "#D97706", "#DC2626", "#0891B2", "#DB2777", "#4F46E5", "#65A30D",
                  "#0D9488", "#EA580C", "#9333EA", "#0369A1", "#B45309", "#BE123C", "#15803D", "#6D28D9"]


def load_dataset(path: Path | None = None) -> dict[str, Any]:
    return json.loads((path or DATASET_PATH).read_text(encoding="utf-8"))


class _Report:
    def __init__(self) -> None:
        self.created: dict[str, int] = defaultdict(int)
        self.existing: dict[str, int] = defaultdict(int)
        self.conflicts: list[dict] = []
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.skipped: list[dict] = []

    def made(self, kind: str, was_created: bool) -> None:
        (self.created if was_created else self.existing)[kind] += 1

    def as_dict(self) -> dict:
        return {
            "created": dict(self.created), "already_present": dict(self.existing),
            "conflicts": self.conflicts, "warnings": self.warnings, "errors": self.errors, "skipped": self.skipped,
        }


def _workload(req: dict, n_groups: int) -> int:
    if req.get("workload_hours_override") is not None:
        return req["workload_hours_override"]
    if req["is_excluded"]:
        return 0
    if req["session_type"] == "PRACTICAL" and n_groups:
        return req["weekly_hours"] * n_groups
    return req["weekly_hours"]


def validate_dataset(ds: dict) -> tuple[list[str], list[str], list[dict]]:
    """Pure checks on the dataset itself. Returns (errors, warnings, reconciliation rows)."""
    errors: list[str] = []
    warnings: list[str] = []
    fac_codes = [f[1] for f in ds["faculty_data"]]
    subj_codes = [s[0] for s in ds["subjects_data"]]
    for label, codes in (("faculty code", fac_codes), ("subject code", subj_codes)):
        dup = {c for c in codes if codes.count(c) > 1}
        if dup:
            errors.append(f"Duplicate {label}(s): {sorted(dup)}")
    divisions = {d[0] for d in ds["divisions_meta"]}
    fixed = {f"{p}{i}": div for div, p in ds["fixed_batch_prefixes"] for i in (1, 2, 3)}
    be_groups = {g[0]: "BE" for g in ds["be_op_groups"]}
    batch_div = {**fixed, **be_groups}
    row_indexes = {r[0] for r in ds["raw_load_rows"]}
    used_rows: set[int] = set()
    per_fac: dict[str, int] = defaultdict(int)
    for r in ds["requirements"]:
        used_rows.add(r["row_idx"])
        if r["faculty_code"] not in fac_codes:
            errors.append(f"Row {r['row_idx']}: unknown faculty {r['faculty_code']}")
        if r["subj_code"] not in subj_codes:
            errors.append(f"Row {r['row_idx']}: unknown subject {r['subj_code']}")
        if r["div_name"] and r["div_name"] not in divisions:
            errors.append(f"Row {r['row_idx']}: unknown division {r['div_name']}")
        if r.get("secondary_code") and r["secondary_code"] not in fac_codes:
            errors.append(f"Row {r['row_idx']}: unknown secondary faculty {r['secondary_code']}")
        for g in r["group_names"] or []:
            if g not in batch_div:
                errors.append(f"Row {r['row_idx']}: unknown batch {g}")
            elif batch_div[g] != r["div_name"]:
                errors.append(f"Row {r['row_idx']}: batch {g} belongs to {batch_div[g]}, not {r['div_name']}")
        per_fac[r["faculty_code"]] += _workload(r, len(r["group_names"] or []))
    for idx in sorted(row_indexes - used_rows):
        warnings.append(f"Load-sheet row {idx} has no teaching requirement derived from it")
    recon = []
    for sr, code, name, psem, teach, total in ds["faculty_data"]:
        derived = per_fac.get(code, 0)
        recon.append({"faculty": code, "reported_teaching": teach, "derived_from_requirements": derived,
                      "match": derived == teach, "project_seminar": psem, "reported_total": total})
    return errors, warnings, recon


def import_dataset(db: Session, ds: dict | None = None, *, dry_run: bool = False, actor: str = "system") -> dict:
    ds = ds or load_dataset()
    rep = _Report()
    errors, warnings, recon = validate_dataset(ds)
    rep.errors.extend(errors)
    rep.warnings.extend(warnings)
    if errors:
        return {**rep.as_dict(), "dry_run": dry_run, "applied": False, "reconciliation": recon}

    # ---- term -------------------------------------------------------------------------------
    term = db.query(AcademicTerm).filter(AcademicTerm.name == TERM_NAME).first()
    if term is None:
        placeholder = db.query(AcademicTerm).filter(AcademicTerm.name == PLACEHOLDER_TERM_NAME).first()
        if placeholder is not None and db.query(Division).filter(Division.term_id == placeholder.id).count() == 0:
            placeholder.name = TERM_NAME
            term = placeholder
            rep.warnings.append(f"Empty placeholder term '{PLACEHOLDER_TERM_NAME}' renamed to '{TERM_NAME}'")
            rep.made("term", False)
        else:
            others = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).count()
            term = AcademicTerm(name=TERM_NAME, is_active=others == 0)
            db.add(term)
            db.flush()
            rep.made("term", True)
            if others:
                rep.warnings.append("Another active term already exists; the new term was created inactive")
    else:
        rep.made("term", False)
    db.flush()

    # ---- rooms ------------------------------------------------------------------------------
    rooms: dict[str, Room] = {}
    for code, name, rtype, _floor, notes in ds["rooms_data"]:
        room = db.query(Room).filter(Room.code == code).first()
        if room is None:
            room = Room(code=code, name=name, room_type=rtype, active=True, notes=notes)
            db.add(room)
            rep.made("rooms", True)
        else:
            rep.made("rooms", False)
            if room.room_type != rtype:
                rep.conflicts.append({"entity": "room", "key": code, "field": "room_type", "existing": room.room_type, "source": rtype})
        rooms[code] = room
    db.flush()

    # ---- faculty (+ NONE external) ----------------------------------------------------------
    none = db.query(Faculty).filter(Faculty.code == "NONE").first()
    if none is None:
        db.add(Faculty(code="NONE", full_name="External / Non-Department Faculty", color_hex="#64748B", is_external=True,
                       max_weekly_hours=None, max_daily_hours=None, max_consecutive_hours=None, active=True))
        rep.made("faculty_none", True)
    else:
        rep.made("faculty_none", False)
    fac: dict[str, Faculty] = {}
    for sr, code, full_name, psem, teach, total in ds["faculty_data"]:
        f = db.query(Faculty).filter(Faculty.code == code).first()
        if f is None:
            f = Faculty(code=code, full_name=full_name, color_hex=FACULTY_COLORS[(sr - 1) % len(FACULTY_COLORS)],
                        max_weekly_hours=None, sr_no=sr, project_seminar_hours=psem,
                        reported_teaching_hours=teach, reported_total_hours=total, active=True)
            db.add(f)
            rep.made("faculty", True)
        else:
            rep.made("faculty", False)
            if f.full_name.strip() != full_name.strip():
                rep.conflicts.append({"entity": "faculty", "key": code, "field": "full_name", "existing": f.full_name, "source": full_name})
            for attr, val in (("sr_no", sr), ("project_seminar_hours", psem), ("reported_teaching_hours", teach), ("reported_total_hours", total)):
                if getattr(f, attr) is None:  # fill only empty fields; never overwrite
                    setattr(f, attr, val)
        fac[code] = f
    db.flush()

    # ---- subjects ---------------------------------------------------------------------------
    subjects: dict[str, Subject] = {}
    for code, name, short, year, category, th, pr, tut, notes in ds["subjects_data"]:
        s = db.query(Subject).filter(Subject.code == code).first()
        if s is None:
            s = Subject(code=code, name=name, short_name=short,
                        subject_kind="PROJECT" if category == "PROJECT" else "REGULAR",
                        is_compulsory=category == "COMPULSORY", is_archived=category == "NON_ENTC",
                        batch_scheduling_mode="INDEPENDENT" if code in INDEPENDENT_SUBJECTS else "COORDINATED",
                        year_level=year, category=category, syllabus_th_hours=th, syllabus_pr_hours=pr,
                        syllabus_tut_hours=tut, notes=notes)
            db.add(s)
            rep.made("subjects", True)
        else:
            rep.made("subjects", False)
            if s.name.strip().lower() != name.strip().lower():
                rep.conflicts.append({"entity": "subject", "key": code, "field": "name", "existing": s.name, "source": name})
        subjects[code] = s
    db.flush()

    # ---- divisions & batches ----------------------------------------------------------------
    divisions: dict[str, Division] = {}
    for name, year, count, room_code, combined in ds["divisions_meta"]:
        d = db.query(Division).filter(Division.term_id == term.id, Division.name == name).first()
        if d is None:
            d = Division(term_id=term.id, name=name, year_level=year, home_room_id=rooms[room_code].id,
                         student_count=count, is_combined=combined)
            db.add(d)
            rep.made("divisions", True)
        else:
            rep.made("divisions", False)
        divisions[name] = d
    db.flush()

    batches: dict[str, BatchGroup] = {}

    def _batch(div: str, name: str, gtype: str, subj: Subject | None, prov: bool, notes: str) -> None:
        b = db.query(BatchGroup).filter(BatchGroup.division_id == divisions[div].id, BatchGroup.name == name).first()
        if b is None:
            b = BatchGroup(division_id=divisions[div].id, name=name, group_type=gtype,
                           subject_id=subj.id if subj else None, is_provisional=prov, notes=notes)
            db.add(b)
            rep.made("batch_groups", True)
        else:
            rep.made("batch_groups", False)
        batches[name] = b

    for div, prefix in ds["fixed_batch_prefixes"]:
        for i in (1, 2, 3):
            _batch(div, f"{prefix}{i}", "FIXED_BATCH", None, False, f"Fixed {div} practical batch {prefix}{i}")
    for gname, subj_code, notes in ds["be_op_groups"]:
        _batch("BE", gname, "OPERATIONAL_GROUP", subjects[subj_code], True, notes)
    db.flush()

    # ---- load sheet provenance --------------------------------------------------------------
    upload = db.query(LoadSheetUpload).filter(LoadSheetUpload.term_id == term.id, LoadSheetUpload.filename == UPLOAD_FILENAME).first()
    if upload is None:
        upload = LoadSheetUpload(term_id=term.id, filename=UPLOAD_FILENAME, source_type="LEGACY_IMPORT", status="APPLIED",
                                 row_count=len(ds["raw_load_rows"]), summary_json=json.dumps(ds["upload_summary"]),
                                 notes="Verified transcription of the AY 2026-27 Term-II faculty workload sheets, imported from the V1 seed.",
                                 uploaded_by=actor)
        db.add(upload)
        db.flush()
        rep.made("load_sheet_uploads", True)
    else:
        rep.made("load_sheet_uploads", False)
    raw_rows: dict[int, LoadSheetRow] = {}
    for idx, sr, code, fname, div_txt, subj_txt, th, pr, tot, psem, tload, gtot in ds["raw_load_rows"]:
        row = db.query(LoadSheetRow).filter(LoadSheetRow.upload_id == upload.id, LoadSheetRow.row_index == idx).first()
        if row is None:
            row = LoadSheetRow(upload_id=upload.id, row_index=idx, sr_no=sr, faculty_id=fac[code].id, raw_faculty_code=code,
                               raw_faculty_name=fname, raw_division_text=div_txt, raw_subject_name=subj_txt,
                               raw_th_hours=th, raw_pr_hours=pr, raw_total_hours=tot, raw_proj_sem_hours=psem,
                               raw_teaching_load=tload, raw_grand_total=gtot, is_immutable=True)
            db.add(row)
            rep.made("load_sheet_rows", True)
        else:
            rep.made("load_sheet_rows", False)
        raw_rows[idx] = row
    db.flush()

    corrections: dict[str, DataCorrection] = {}
    for c in ds["corrections"]:
        existing = db.query(DataCorrection).filter(DataCorrection.term_id == term.id, DataCorrection.ref_key == c["ref_key"]).first()
        if existing is None:
            existing = DataCorrection(term_id=term.id, load_row_id=raw_rows[c["row_index"]].id, ref_key=c["ref_key"],
                                      correction_type=c["correction_type"], title=c["title"], description=c["description"],
                                      raw_summary=c["raw_summary"], interpreted_summary=c["interpreted_summary"],
                                      status=c["status"], approved_by=c["approved_by"],
                                      approved_at=datetime.now(timezone.utc) if c["status"] == "APPROVED" else None)
            db.add(existing)
            rep.made("data_corrections", True)
        else:
            rep.made("data_corrections", False)
        corrections[c["ref_key"]] = existing
    db.flush()

    # ---- academic loads ---------------------------------------------------------------------
    for r in ds["requirements"]:
        if r["is_excluded"] or not r["div_name"]:
            rep.skipped.append({"row": r["row_idx"], "faculty": r["faculty_code"], "subject": r["subj_code"],
                                "reason": "Excluded (external department load); kept in load-sheet rows and corrections, not scheduled"})
            continue
        gids = [batches[g].id for g in (r["group_names"] or [])]
        gjson = json.dumps(gids)
        row = raw_rows[r["row_idx"]]
        div = divisions[r["div_name"]]
        subj = subjects[r["subj_code"]]
        dup = db.query(AcademicLoad).filter(
            AcademicLoad.term_id == term.id, AcademicLoad.load_row_id == row.id, AcademicLoad.division_id == div.id,
            AcademicLoad.subject_id == subj.id, AcademicLoad.session_type == r["session_type"],
            AcademicLoad.group_ids_json == gjson).first()
        if dup is not None:
            rep.made("academic_loads", False)
            continue
        corr = corrections.get(r["correction"]) if r.get("correction") else None
        db.add(AcademicLoad(
            term_id=term.id, division_id=div.id, subject_id=subj.id, faculty_id=fac[r["faculty_code"]].id,
            secondary_faculty_id=fac[r["secondary_code"]].id if r.get("secondary_code") else None,
            display_faculty_code=r.get("display_fac") or r["faculty_code"],
            session_type=r["session_type"], weekly_hours=r["weekly_hours"], block_size=r["session_block_size"] if "session_block_size" in r else r["block_size"],
            group_ids_json=gjson, is_mandatory=True, active=True, notes=r.get("notes") or "",
            attribution_status=r["attribution_status"], is_provisional=bool(r["is_provisional"]),
            priority_tier=r["priority_tier"], syllabus_hours=r.get("syl_hours"),
            syllabus_diff_note=r["diff_note"] if r.get("diff_flag") else "",
            faculty_workload_hours=_workload(r, len(gids)), load_row_id=row.id, correction_id=corr.id if corr else None))
        rep.made("academic_loads", True)
    db.flush()

    # ---- advisory: unresolved items needing approval ----------------------------------------
    pending = [c["title"] for c in ds["corrections"] if c["status"] != "APPROVED"]
    for t in pending:
        rep.warnings.append(f"Needs approval: {t}")
    prov = sum(1 for r in ds["requirements"] if r["is_provisional"] and not r["is_excluded"])
    rep.warnings.append(f"{prov} provisional academic load(s) (e.g. BE operational groups) are editable and unverified")

    if dry_run:
        db.rollback()
    else:
        db.add(AuditLog(actor_username=actor, action="IMPORT_VERIFIED_ACADEMIC_DATA", entity_type="AcademicTerm",
                        entity_id=str(term.id), detail_json=json.dumps({"created": dict(rep.created)})))
        db.commit()
    return {**rep.as_dict(), "dry_run": dry_run, "applied": not dry_run, "reconciliation": recon}
