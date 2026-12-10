"""Academic Load Verification, Subject & Curriculum Manager, Capacity Recalculation & Block Palette (V17 Parts 1 & 2)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.academic import (
    Division,
    Faculty,
    PracticalGroup,
    Room,
    Subject,
    SubjectRoomPreference,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduledSession
from app.models.system import AuditLog, SystemSetting
from app.schemas import (
    ConstraintPolicyUpdateRequest,
    SubjectCreateRequest,
    SubjectDivisionAssignment,
    SubjectUpdateRequest,
    VerificationApproveRequest,
    VerificationRowUpdateRequest,
)
from app.services.handmade_importer import _resolve_subject_candidate, parse_master_workbook_bytes

REF_DIR = Path(__file__).resolve().parents[3] / "reference-data"
DEFAULT_HANDMADE_PATH = REF_DIR / "Current Master Timetable.xlsx"
DEFAULT_GENERATED_PATH = REF_DIR / "ENTC_Master_Timetable.xlsx"

DEFAULT_CONSTRAINT_POLICY = {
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

# Canonical abbreviation normalization across handmade vs generated headers
VERIFY_ABBR_CANON = {
    "CE": "COMM",
    "OOP": "OOPS",
    "DBM": "DBMS",
    "SBTM": "SBT",
    "I&E": "IE",
    "DM": "DM-DBM",
    "DM-DBM": "DM-DBM",
    "PP": "PROJ-II",
    "PROJ-II": "PROJ-II",
    "ESD-TE": "ESD-TE",
}


def _canon_key(abbr: str, div_name: str, subjects: list[Subject]) -> str:
    up = abbr.strip().upper()
    if up in ("APTITUDE TRAINING", "APT"):
        return "APT"
    if up == "PROJECT PHASE":
        return "Project Phase"
    if up == "ML":
        return "ML"
    if up == "MAR":
        return "MAR"
    if up == "ESD":
        return "ESD-TE" if div_name.startswith("TE") else "ESD"
    if up in VERIFY_ABBR_CANON:
        return VERIFY_ABBR_CANON[up]
    matched, _ = _resolve_subject_candidate(abbr, div_name, subjects)
    return matched.short_name if matched else abbr.strip()


def _aggregate_parsed_slots(parsed: dict, subjects: list[Subject]) -> tuple[dict, dict, dict]:
    """Return per-(div, canon_abbr) stats, faculty totals, and per-class P1-6/P7 fill counts."""
    agg: dict[tuple[str, str], dict] = defaultdict(
        lambda: {
            "raw_abbrs": set(),
            "lec_p16": 0,
            "lec_p7": 0,
            "pr_batch_hrs": 0,
            "pr_batches": defaultdict(int),
            "pr_rooms": set(),
            "th_facs": set(),
            "pr_facs": defaultdict(set),
            "in_legend": False,
        }
    )
    fac_hours: dict[str, dict] = defaultdict(lambda: {"p16_th": 0, "p7_th": 0, "pr": 0, "total": 0})
    class_fill: dict[str, dict] = defaultdict(lambda: {"p16": 0, "p7": 0, "p7_syllabus": 0})
    legend_keys = {k.upper() for k in parsed.get("subject_legend", {})}

    for e in parsed["entries"]:
        div = e["division_name"]
        p = e["start_period"]
        dur = e["duration_periods"]
        if p <= 6:
            class_fill[div]["p16"] += dur
        else:
            class_fill[div]["p7"] += dur
            if e["kind"] == "THEORY":
                class_fill[div]["p7_syllabus"] += dur

        if e["kind"] == "PRACTICAL":
            for it in e["items"]:
                ck = _canon_key(it["subj"], div, subjects)
                rec = agg[(div, ck)]
                rec["raw_abbrs"].add(it["subj"])
                rec["in_legend"] = rec["in_legend"] or (it["subj"].upper() in legend_keys)
                rec["pr_batch_hrs"] += dur
                rec["pr_batches"][it["batch"]] += dur
                if it.get("room"):
                    rec["pr_rooms"].add(it["room"])
                if it.get("fac"):
                    rec["pr_facs"][it["batch"]].add(it["fac"])
                    fac_hours[it["fac"]]["pr"] += dur
                    fac_hours[it["fac"]]["total"] += dur
        else:
            if p == 7 and e["kind"] == "ACTIVITY":
                continue
            raw_abbr = e["subject_abbr"]
            ck = _canon_key(raw_abbr, div, subjects)
            rec = agg[(div, ck)]
            rec["raw_abbrs"].add(raw_abbr)
            rec["in_legend"] = rec["in_legend"] or (raw_abbr.upper() in legend_keys)
            if p <= 6:
                rec["lec_p16"] += dur
            else:
                rec["lec_p7"] += dur
            fcode = (e.get("faculty_code") or "").strip()
            if fcode:
                rec["th_facs"].add(fcode)
                if p <= 6:
                    fac_hours[fcode]["p16_th"] += dur
                else:
                    fac_hours[fcode]["p7_th"] += dur
                fac_hours[fcode]["total"] += dur

    return agg, fac_hours, class_fill


def extract_and_compare_workbooks(
    db: Session,
    term_id: int,
    handmade_bytes: bytes | None = None,
    generated_bytes: bytes | None = None,
    handmade_name: str = "Current Master Timetable.xlsx",
    generated_name: str = "ENTC_Master_Timetable.xlsx",
) -> dict:
    """Compare handmade & generated workbooks side-by-side without inventing missing hours."""
    if handmade_bytes is None:
        if not DEFAULT_HANDMADE_PATH.exists():
            raise HTTPException(status_code=404, detail=f"Reference handmade workbook not found at {DEFAULT_HANDMADE_PATH}")
        handmade_bytes = DEFAULT_HANDMADE_PATH.read_bytes()
        handmade_name = DEFAULT_HANDMADE_PATH.name
    if generated_bytes is None:
        if not DEFAULT_GENERATED_PATH.exists():
            raise HTTPException(status_code=404, detail=f"Reference generated workbook not found at {DEFAULT_GENERATED_PATH}")
        generated_bytes = DEFAULT_GENERATED_PATH.read_bytes()
        generated_name = DEFAULT_GENERATED_PATH.name

    subjects = db.query(Subject).filter(Subject.term_id == term_id).all()
    divisions = {d.name: d for d in db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).all()}
    rooms_by_code = {r.code.upper(): r for r in db.query(Room).filter(Room.active.is_(True)).all()}
    fac_by_id = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == term_id).all()}
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id).all()

    p_hand = parse_master_workbook_bytes(handmade_bytes, handmade_name)
    p_gen = parse_master_workbook_bytes(generated_bytes, generated_name)

    h_agg, h_fac, h_fill = _aggregate_parsed_slots(p_hand, subjects)
    g_agg, g_fac, g_fill = _aggregate_parsed_slots(p_gen, subjects)

    # DB baseline load by (div, short_name)
    subj_by_id = {s.id: s for s in subjects}
    div_by_id = {d.id: d for d in divisions.values()}
    db_by_key: dict[tuple[str, str], dict] = defaultdict(lambda: {"th": 0, "pr_per_batch": 0, "reqs": [], "facs": set()})
    for r in reqs:
        if r.is_excluded or not r.division_id or not r.active:
            continue
        dn = div_by_id[r.division_id].name if r.division_id in div_by_id else ""
        sn = subj_by_id[r.subject_id].short_name if r.subject_id in subj_by_id else ""
        gids = json.loads(r.target_group_ids_json or "[]")
        if r.session_type == "PRACTICAL":
            db_by_key[(dn, sn)]["pr_per_batch"] = max(db_by_key[(dn, sn)]["pr_per_batch"], r.weekly_hours)
        else:
            db_by_key[(dn, sn)]["th"] += r.weekly_hours
        db_by_key[(dn, sn)]["reqs"].append(r.id)
        db_by_key[(dn, sn)]["facs"].add(r.display_faculty_code)

    all_keys = sorted(set(h_agg.keys()) | set(g_agg.keys()) | set(db_by_key.keys()))
    comparison_rows: list[dict] = []
    discrepancies: list[dict] = []
    missing_entries: list[dict] = []
    confirmed_entries: list[dict] = []

    for div_name, canon_abbr in all_keys:
        h = h_agg.get((div_name, canon_abbr))
        g = g_agg.get((div_name, canon_abbr))
        db_entry = db_by_key.get((div_name, canon_abbr))
        subj_obj, _ = _resolve_subject_candidate(canon_abbr, div_name, subjects)

        h_lec = (h["lec_p16"] + h["lec_p7"]) if h else 0
        h_pr_per_batch = (max(h["pr_batches"].values()) if (h and h["pr_batches"]) else 0)
        g_lec = (g["lec_p16"] + g["lec_p7"]) if g else 0
        g_pr_per_batch = (max(g["pr_batches"].values()) if (g and g["pr_batches"]) else 0)

        h_fac_str = ", ".join(sorted(h["th_facs"] | {f for fs in h["pr_facs"].values() for f in fs})) if h else ""
        g_fac_str = ", ".join(sorted(g["th_facs"] | {f for fs in g["pr_facs"].values() for f in fs})) if g else ""
        db_fac_str = ", ".join(sorted(db_entry["facs"])) if db_entry else ""

        in_h = h is not None
        in_g = g is not None
        h_batches = len(h["pr_batches"]) if h else 0
        g_batches = len(g["pr_batches"]) if g else 0

        # Determine classification without automatically declaring differences errors
        classification = "CONFIRMED"
        notes_parts: list[str] = []
        if in_h and not in_g:
            if not h["in_legend"] and canon_abbr in ("APT", "Aptitude Training", "ML", "Project Phase"):
                classification = "MISSING"
                notes_parts.append(f"Present in handmade workbook ({h_lec}h TH, {h_pr_per_batch}h PR) but absent from its legend and generated workbook.")
            else:
                classification = "MISSING"
                notes_parts.append("Present only in handmade workbook.")
        elif in_g and not in_h:
            classification = "CONFLICTING"
            if canon_abbr == "MAR":
                notes_parts.append("In generated workbook/load sheet as MAR (Marathi); handmade uses ML.")
            else:
                notes_parts.append("Present only in generated workbook.")
        else:
            if h_lec != g_lec or h_pr_per_batch != g_pr_per_batch or h_batches != g_batches:
                classification = "CONFLICTING"
                if h_batches != g_batches:
                    notes_parts.append(f"Batch count differs: handmade={h_batches} batch(es) vs generated={g_batches} group(s).")
                if h_lec != g_lec:
                    notes_parts.append(f"Lecture hrs differ: handmade={h_lec}h ({h['lec_p7']}h in P7) vs generated={g_lec}h.")
                if h_pr_per_batch != g_pr_per_batch:
                    notes_parts.append(f"Practical hrs differ: handmade={h_pr_per_batch}h vs generated={g_pr_per_batch}h.")
            elif h_fac_str != g_fac_str:
                classification = "CONFLICTING"
                notes_parts.append(f"Faculty assignment differs: handmade=({h_fac_str or 'Unassigned'}) vs generated=({g_fac_str or 'Unassigned'}).")
            elif h and h["lec_p7"] > 0:
                classification = "INFERRED"
                notes_parts.append(f"Matches weekly hours, though handmade placed {h['lec_p7']}h in P7.")
            else:
                classification = "CONFIRMED"

        if h and h["raw_abbrs"] and any(a != canon_abbr for a in h["raw_abbrs"]):
            notes_parts.append(f"Handmade abbr: {', '.join(sorted(h['raw_abbrs']))}.")

        row_key = f"{div_name}::{canon_abbr}"
        pref_rooms = sorted((h["pr_rooms"] if h else set()) | (g["pr_rooms"] if g else set()))
        pref_room_ids = [rooms_by_code[rc].id for rc in pref_rooms if rc in rooms_by_code]

        row_obj = {
            "row_key": row_key,
            "division_name": div_name,
            "division_id": divisions[div_name].id if div_name in divisions else None,
            "subject_id": subj_obj.id if subj_obj else None,
            "subject_code": subj_obj.code if subj_obj else canon_abbr,
            "subject_name": subj_obj.name if subj_obj else (
                "Aptitude Training" if canon_abbr == "APT" else ("Machine Learning / Marathi (ML)" if canon_abbr == "ML" else canon_abbr)
            ),
            "short_name": canon_abbr,
            "requirement_ids": db_entry["reqs"] if db_entry else [],
            "faculty_code": h_fac_str or g_fac_str or db_fac_str or "UNASSIGNED",
            "handmade_faculty": h_fac_str or ("Unassigned" if in_h else "-"),
            "generated_faculty": g_fac_str or "-",
            "lec_hours": g_lec if (in_g and db_entry) else h_lec,
            "pr_hours": g_pr_per_batch if (in_g and db_entry) else h_pr_per_batch,
            "handmade_lec_hours": h_lec,
            "handmade_lec_p7": h["lec_p7"] if h else 0,
            "handmade_pr_hours": h_pr_per_batch,
            "handmade_batches": h_batches,
            "generated_lec_hours": g_lec,
            "generated_pr_hours": g_pr_per_batch,
            "generated_batches": g_batches,
            "db_lec_hours": db_entry["th"] if db_entry else None,
            "db_pr_hours": db_entry["pr_per_batch"] if db_entry else None,
            "lab_preferences": ", ".join(pref_rooms),
            "preferred_room_ids": pref_room_ids,
            "in_handmade": in_h,
            "in_generated": in_g,
            "in_handmade_legend": bool(h["in_legend"]) if h else False,
            "classification": classification,
            "status": "CONFIRMED" if classification == "CONFIRMED" else "PENDING",
            "notes": " ".join(notes_parts) or "Matches across handmade timetable, generated timetable, and load sheet.",
        }
        comparison_rows.append(row_obj)
        if classification == "CONFIRMED":
            confirmed_entries.append(row_obj)
        elif classification == "MISSING":
            missing_entries.append(row_obj)
        else:
            discrepancies.append(row_obj)

    pending_questions = [
        {
            "id": "q_aptitude",
            "title": "Aptitude Training (Missing from Handmade Legend)",
            "detail": "Appears 5h/wk in SE-A and 5h/wk in SE-B (P1-P6) of Current Master Timetable.xlsx with no faculty listed and no legend entry.",
            "suggestion": "Enable Aptitude Training as a configurable TRAINING activity in Subject & Curriculum Manager and assign trainer or keep unassigned.",
        },
        {
            "id": "q_ml_mar",
            "title": "ML vs Marathi (MAR) Abbreviation Diff",
            "detail": "Handmade timetable schedules 'ML' (PG in SE-A, AOV in SE-B; no DDK or VMJ/PG) where generated/load sheet uses 'MAR' (Marathi).",
            "suggestion": "Verify whether ML represents Marathi or a separate subject, and confirm SE-A faculty.",
        },
        {
            "id": "q_be_batches",
            "title": "BE Rotating Batches (B1-B3) & Project Phase (8h)",
            "detail": "Handmade runs 3 BE rotating batches (B1, B2, B3) over 4 afternoons + 8h Project Phase + 6h DM, whereas generated used 1 provisional group (BE-*-G1) and 4h DM-DBM.",
            "suggestion": "Kept faithfully in v1_org; choose active curriculum target before running automatic or manual builds.",
        },
        {
            "id": "q_p7_policy",
            "title": "Period 7 (P7) Lecture Overflow vs Activities Only",
            "detail": "Handmade uses 3:45-4:45 PM for overflow SE/TE lectures (EA, PM, ML, ESDL, TE-A BCS, TE-B NCS); generated restricts P7 (3:45-4:30) strictly to institutional activities.",
            "suggestion": "Keep strict in Standard Automatic mode; allow P7/soft warnings cleanly in Imported Handmade & custom builder modes.",
        },
    ]

    # Save snapshot to SystemSetting so user edits persist cleanly across reloads
    rows_setting = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification_rows").first()
    if not rows_setting:
        db.add(
            SystemSetting(
                key="curriculum_verification_rows",
                value_json=json.dumps(comparison_rows),
                description="Extracted and editable curriculum verification dataset comparing handmade and generated workbooks.",
            )
        )
    else:
        # Preserve any existing manual confirmations/edits when re-extracting unless empty
        try:
            existing_by_key = {r["row_key"]: r for r in json.loads(rows_setting.value_json or "[]")}
        except Exception:
            existing_by_key = {}
        merged = []
        for row in comparison_rows:
            prev = existing_by_key.get(row["row_key"])
            if prev and prev.get("status") == "CONFIRMED":
                row["lec_hours"] = prev.get("lec_hours", row["lec_hours"])
                row["pr_hours"] = prev.get("pr_hours", row["pr_hours"])
                row["faculty_code"] = prev.get("faculty_code", row["faculty_code"])
                row["status"] = "CONFIRMED"
            merged.append(row)
        comparison_rows = merged
        rows_setting.value_json = json.dumps(comparison_rows)

    db.commit()

    return {
        "workbooks": {"handmade": handmade_name, "generated": generated_name},
        "summary": {
            "total_entries": len(comparison_rows),
            "confirmed_count": len(confirmed_entries),
            "missing_count": len(missing_entries),
            "discrepancy_count": len(discrepancies),
            "pending_count": sum(1 for r in comparison_rows if r["status"] != "CONFIRMED"),
        },
        "class_fill": {"handmade": dict(h_fill), "generated": dict(g_fill)},
        "faculty_comparison": {
            fcode: {
                "handmade": h_fac.get(fcode, {"p16_th": 0, "p7_th": 0, "pr": 0, "total": 0}),
                "generated": g_fac.get(fcode, {"p16_th": 0, "p7_th": 0, "pr": 0, "total": 0}),
                "db_reported": next((f.reported_teaching_hours for f in fac_by_id.values() if f.code == fcode), None),
            }
            for fcode in sorted(set(h_fac.keys()) | set(g_fac.keys()) | {f.code for f in fac_by_id.values()})
        },
        "rows": comparison_rows,
        "confirmed_entries": confirmed_entries,
        "missing_entries": missing_entries,
        "discrepancies": discrepancies,
        "pending_questions": pending_questions,
    }


def get_constraint_policy(db: Session) -> dict:
    row = db.query(SystemSetting).filter(SystemSetting.key == "constraint_policy").first()
    if not row or not row.value_json:
        return dict(DEFAULT_CONSTRAINT_POLICY)
    try:
        data = json.loads(row.value_json)
        return {**DEFAULT_CONSTRAINT_POLICY, **data}
    except Exception:
        return dict(DEFAULT_CONSTRAINT_POLICY)


def update_constraint_policy(
    db: Session,
    payload: ConstraintPolicyUpdateRequest,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    val = payload.model_dump()
    row = db.query(SystemSetting).filter(SystemSetting.key == "constraint_policy").first()
    if not row:
        db.add(SystemSetting(key="constraint_policy", value_json=json.dumps(val), description="Hard vs soft scheduling constraint policy"))
    else:
        row.value_json = json.dumps(val)
    db.add(
        AuditLog(
            actor_username=actor_username,
            actor_role=actor_role,
            action="UPDATE_CONSTRAINT_POLICY",
            entity_type="SystemSetting",
            entity_id="constraint_policy",
            details_json=json.dumps(val),
        )
    )
    db.commit()
    return val


def get_verification_state(db: Session, term_id: int) -> dict:
    verif_row = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification").first()
    meta = {"status": "PENDING_REVIEW", "approved_by": None, "approved_at": None, "notes": ""}
    if verif_row and verif_row.value_json:
        try:
            meta = {**meta, **json.loads(verif_row.value_json)}
        except Exception:
            pass

    rows_setting = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification_rows").first()
    if rows_setting and rows_setting.value_json:
        try:
            rows = json.loads(rows_setting.value_json)
        except Exception:
            rows = []
    else:
        extracted = extract_and_compare_workbooks(db, term_id)
        rows = extracted["rows"]

    return {
        "verification": meta,
        "constraint_policy": get_constraint_policy(db),
        "rows": rows,
        "summary": {
            "total": len(rows),
            "confirmed": sum(1 for r in rows if r.get("status") == "CONFIRMED"),
            "pending": sum(1 for r in rows if r.get("status") != "CONFIRMED"),
            "missing": sum(1 for r in rows if r.get("classification") == "MISSING"),
            "conflicting": sum(1 for r in rows if r.get("classification") == "CONFLICTING"),
        },
        "capacity_impact": calculate_capacity_impact(db, term_id),
    }


def update_verification_row(
    db: Session,
    term_id: int,
    row_key: str,
    payload: VerificationRowUpdateRequest,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    state = get_verification_state(db, term_id)
    rows = state["rows"]
    target = next((r for r in rows if r["row_key"] == row_key), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Verification row '{row_key}' not found")

    if payload.faculty_code is not None:
        target["faculty_code"] = payload.faculty_code.strip()
    if payload.lec_hours is not None:
        target["lec_hours"] = max(0, payload.lec_hours)
    if payload.pr_hours is not None:
        target["pr_hours"] = max(0, payload.pr_hours)
    if payload.preferred_room_ids is not None:
        target["preferred_room_ids"] = payload.preferred_room_ids
        rms = {r.id: r.code for r in db.query(Room).all()}
        target["lab_preferences"] = ", ".join(rms[rid] for rid in payload.preferred_room_ids if rid in rms)
    if payload.status is not None:
        target["status"] = payload.status
    if payload.notes is not None:
        target["notes"] = payload.notes

    # Sync linked TeachingRequirements if the row maps to existing active reqs and user edited hours/faculty
    fac_lookup = {f.code.upper(): f for f in db.query(Faculty).filter(Faculty.term_id == term_id).all()}
    req_ids = target.get("requirement_ids") or []
    if req_ids and (payload.lec_hours is not None or payload.pr_hours is not None or payload.faculty_id is not None or payload.faculty_code is not None):
        linked_reqs = db.query(TeachingRequirement).filter(TeachingRequirement.id.in_(req_ids)).all()
        fac_obj = fac_lookup.get((target.get("faculty_code") or "").upper()) if not payload.faculty_id else db.query(Faculty).filter(Faculty.id == payload.faculty_id).first()
        for lr in linked_reqs:
            if lr.session_type == "PRACTICAL" and payload.pr_hours is not None:
                lr.weekly_hours = max(0, payload.pr_hours)
                lr.active = lr.weekly_hours > 0
                gids = json.loads(lr.target_group_ids_json or "[]")
                lr.sessions_per_week = max(0, lr.weekly_hours // max(1, lr.session_block_size))
                lr.faculty_workload_hours = lr.weekly_hours * max(1, len(gids))
            elif lr.session_type != "PRACTICAL" and payload.lec_hours is not None:
                lr.weekly_hours = max(0, payload.lec_hours)
                lr.active = lr.weekly_hours > 0
                lr.sessions_per_week = lr.weekly_hours
                lr.faculty_workload_hours = lr.weekly_hours
            if payload.faculty_code and payload.faculty_code.strip().upper() == "NONE" and payload.faculty_id is None:
                lr.faculty_id = None
                lr.secondary_faculty_id = None
                lr.display_faculty_code = "NONE"
                lr.faculty_workload_hours = 0
            elif fac_obj and (payload.faculty_id is not None or (payload.faculty_code and "," not in payload.faculty_code)):
                lr.faculty_id = fac_obj.id
                lr.secondary_faculty_id = None
                lr.display_faculty_code = fac_obj.code
            lr.verification_status = "CONFIRMED" if target["status"] == "CONFIRMED" else lr.verification_status

    rows_setting = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification_rows").first()
    if rows_setting:
        rows_setting.value_json = json.dumps(rows)

    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="UPDATE_VERIFICATION_ROW",
            entity_type="VerificationRow",
            entity_id=row_key,
            details_json=json.dumps(payload.model_dump(exclude_none=True)),
        )
    )
    db.commit()
    return get_verification_state(db, term_id)


def approve_verification_load(
    db: Session,
    term_id: int,
    payload: VerificationApproveRequest,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    """Confirm individual rows or approve the complete academic load so Manual Builder becomes ready."""
    state = get_verification_state(db, term_id)
    rows = state["rows"]
    row_keys_set = set(payload.row_keys)

    for r in rows:
        if not row_keys_set or r["row_key"] in row_keys_set:
            r["status"] = "CONFIRMED"

    rows_setting = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification_rows").first()
    if rows_setting:
        rows_setting.value_json = json.dumps(rows)

    if payload.constraint_policy is not None:
        update_constraint_policy(db, payload.constraint_policy, actor_username=actor_username, actor_role=actor_role)

    # Full dataset approval when row_keys is empty or all rows are confirmed
    all_confirmed = (not row_keys_set) or all(r.get("status") == "CONFIRMED" for r in rows)
    verif_row = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification").first()
    meta = json.loads(verif_row.value_json or "{}") if verif_row else {}
    if all_confirmed:
        meta["status"] = "APPROVED"
        meta["approved_by"] = actor_username
        meta["approved_at"] = datetime.now(timezone.utc).isoformat()
        if payload.notes:
            meta["notes"] = payload.notes
    if not verif_row:
        db.add(SystemSetting(key="curriculum_verification", value_json=json.dumps(meta), description="Academic load approval"))
    else:
        verif_row.value_json = json.dumps(meta)

    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="APPROVE_ACADEMIC_LOAD" if all_confirmed else "CONFIRM_VERIFICATION_ROWS",
            entity_type="AcademicTerm",
            entity_id=str(term_id),
            details_json=json.dumps({"all_confirmed": all_confirmed, "row_count": len(row_keys_set) or len(rows)}),
        )
    )
    db.commit()
    return get_verification_state(db, term_id)


def reset_verification_load(
    db: Session,
    term_id: int,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    verif_row = db.query(SystemSetting).filter(SystemSetting.key == "curriculum_verification").first()
    if verif_row:
        meta = json.loads(verif_row.value_json or "{}")
        meta["status"] = "PENDING_REVIEW"
        meta["approved_by"] = None
        meta["approved_at"] = None
        verif_row.value_json = json.dumps(meta)
    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="RESET_CURRICULUM_VERIFICATION",
            entity_type="AcademicTerm",
            entity_id=str(term_id),
        )
    )
    db.commit()
    return get_verification_state(db, term_id)


def calculate_capacity_impact(db: Session, term_id: int) -> dict:
    """Recalculate weekly class load, practical slots, lab demand & faculty load against 30h P1-P6 capacity."""
    divisions = db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).order_by(Division.id).all()
    reqs = db.query(TeachingRequirement).filter(
        TeachingRequirement.term_id == term_id,
        TeachingRequirement.active.is_(True),
        TeachingRequirement.is_excluded.is_(False),
    ).all()
    labs = db.query(Room).filter(Room.room_type == "LAB", Room.active.is_(True)).all()
    subjects = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term_id).all()}

    div_lec: dict[int, int] = defaultdict(int)
    div_prac_slots: dict[int, int] = defaultdict(int)
    div_prac_batch_hours: dict[int, int] = defaultdict(int)
    fac_req_hrs: dict[int, int] = defaultdict(int)
    # Collapse coordinated split practical requirements (e.g. KDP SA1,SA2 + PDA SA3 -> 2 class slots per week)
    prac_groups_seen: dict[tuple[int, int], int] = {}

    for r in reqs:
        if r.division_id is None:
            continue
        subj = subjects.get(r.subject_id)
        if subj and subj.is_archived:
            continue
        gids = json.loads(r.target_group_ids_json or "[]")
        if r.session_type == "PRACTICAL":
            div_prac_batch_hours[r.division_id] += r.weekly_hours * max(1, len(gids))
            prev = prac_groups_seen.get((r.division_id, r.subject_id), 0)
            prac_groups_seen[(r.division_id, r.subject_id)] = max(prev, r.weekly_hours)
            if r.faculty_id:
                fac_req_hrs[r.faculty_id] += r.weekly_hours * max(1, len(gids))
        else:
            div_lec[r.division_id] += r.weekly_hours
            if r.faculty_id:
                fac_req_hrs[r.faculty_id] += r.weekly_hours

    for (div_id, _), hrs in prac_groups_seen.items():
        div_prac_slots[div_id] += hrs

    div_rows = []
    overflow_warnings = []
    for d in divisions:
        tot_slots = div_lec[d.id] + div_prac_slots[d.id]
        exceeds = tot_slots > 30
        if exceeds:
            overflow_warnings.append(
                f"{d.name}: requested {tot_slots} class periods/week exceeds 30 P1-P6 slots (+{tot_slots - 30}h overflow)."
            )
        div_rows.append(
            {
                "division_id": d.id,
                "division_name": d.name,
                "lecture_hours": div_lec[d.id],
                "practical_class_hours": div_prac_slots[d.id],
                "practical_batch_hours": div_prac_batch_hours[d.id],
                "total_class_hours": tot_slots,
                "capacity_hours": 30,
                "remaining_capacity_hours": 30 - tot_slots,
                "exceeds_capacity": exceeds,
            }
        )

    total_lab_demand = sum(div_prac_batch_hours.values())
    total_lab_capacity = len(labs) * 30
    return {
        "divisions": div_rows,
        "overflow_warnings": overflow_warnings,
        "has_capacity_overflow": bool(overflow_warnings),
        "total_lab_batch_hours": total_lab_demand,
        "total_lab_capacity_hours": total_lab_capacity,
        "active_faculty_count": len(fac_req_hrs),
        "total_teaching_hours": sum(fac_req_hrs.values()),
    }


def list_subjects_manager(db: Session, term_id: int, include_archived: bool = False) -> dict:
    subjs = db.query(Subject).filter(Subject.term_id == term_id).order_by(Subject.year_level, Subject.short_name).all()
    if not include_archived:
        subjs = [s for s in subjs if not getattr(s, "is_archived", False)]
    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).all()}
    facs = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == term_id).all()}
    prefs = db.query(SubjectRoomPreference).filter(SubjectRoomPreference.term_id == term_id).order_by(SubjectRoomPreference.priority_rank).all()
    rooms = {r.id: r for r in db.query(Room).all()}
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id).all()

    prefs_by_subj: dict[int, list[dict]] = defaultdict(list)
    for p in prefs:
        if p.subject_id and p.room_id in rooms:
            prefs_by_subj[p.subject_id].append({"room_id": p.room_id, "room_code": rooms[p.room_id].code, "priority_rank": p.priority_rank})

    reqs_by_subj: dict[int, list[TeachingRequirement]] = defaultdict(list)
    for r in reqs:
        reqs_by_subj[r.subject_id].append(r)

    items = []
    for s in subjs:
        s_reqs = reqs_by_subj.get(s.id, [])
        items.append(
            {
                "id": s.id,
                "code": s.code,
                "name": s.name,
                "short_name": s.short_name,
                "year_level": s.year_level,
                "category": s.category,
                "subject_kind": getattr(s, "subject_kind", "REGULAR"),
                "batch_scheduling_mode": getattr(s, "batch_scheduling_mode", "COORDINATED") or "COORDINATED",
                "is_compulsory": getattr(s, "is_compulsory", True),
                "is_archived": getattr(s, "is_archived", False),
                "preferred_periods": json.loads(getattr(s, "preferred_periods_json", "[]") or "[]"),
                "eligible_labs": prefs_by_subj.get(s.id, []),
                "notes": s.notes,
                "requirements": [
                    {
                        "id": r.id,
                        "division_id": r.division_id,
                        "division_name": divs[r.division_id].name if r.division_id in divs else "External",
                        "faculty_id": r.faculty_id,
                        "faculty_code": r.display_faculty_code,
                        "faculty_name": facs[r.faculty_id].full_name if r.faculty_id in facs else ("External / Non-Department Faculty" if (r.display_faculty_code or "").upper() == "NONE" else "Unassigned"),
                        "session_type": r.session_type,
                        "weekly_hours": r.weekly_hours,
                        "block_size": r.session_block_size,
                        "batches": r.target_group_labels,
                        "active": r.active,
                        "is_supplementary": bool(getattr(r, "is_supplementary", False)),
                        "source_type": getattr(r, "source_type", "LOAD_SHEET"),
                    }
                    for r in s_reqs
                ],
            }
        )

    return {
        "subjects": items,
        "capacity_impact": calculate_capacity_impact(db, term_id),
    }


def _apply_division_assignments(
    db: Session,
    term_id: int,
    subj: Subject,
    assignments: list[SubjectDivisionAssignment],
    preferred_periods: list[int],
    source_type: str = "SUBJECT_MANAGER",
) -> None:
    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == term_id).all()}
    facs = {f.id: f for f in db.query(Faculty).filter(Faculty.term_id == term_id).all()}
    groups_by_div: dict[int, list[PracticalGroup]] = defaultdict(list)
    for g in db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id, PracticalGroup.active.is_(True)).all():
        groups_by_div[g.division_id].append(g)

    for asgn in assignments:
        div = divs.get(asgn.division_id)
        if not div:
            continue
        fac = facs.get(asgn.faculty_id) if asgn.faculty_id else None
        sec = facs.get(asgn.secondary_faculty_id) if asgn.secondary_faculty_id else None
        f_disp = fac.code if fac else ("NONE" if (asgn.display_faculty_code or "").upper() in ("", "UNASSIGNED", "NONE") else asgn.display_faculty_code)
        if fac and sec:
            f_disp = f"{fac.code} / {sec.code}"

        pref_json = json.dumps(asgn.preferred_periods or preferred_periods)
        kind_up = (subj.subject_kind or "REGULAR").upper()
        whole_session_type = (
            kind_up if kind_up in ("TRAINING", "ACTIVITY", "SPECIAL", "TUTORIAL") else "THEORY"
        )

        # Remove previous manager-created rows for same (subj, div) or update cleanly
        if asgn.lec_hours > 0 or asgn.tut_hours > 0:
            hrs = asgn.lec_hours + asgn.tut_hours
            stype = "TUTORIAL" if (asgn.tut_hours > 0 and asgn.lec_hours == 0) else whole_session_type
            existing = (
                db.query(TeachingRequirement)
                .filter(
                    TeachingRequirement.term_id == term_id,
                    TeachingRequirement.subject_id == subj.id,
                    TeachingRequirement.division_id == div.id,
                    TeachingRequirement.session_type != "PRACTICAL",
                )
                .first()
            )
            if existing:
                existing.faculty_id = fac.id if fac else None
                existing.secondary_faculty_id = sec.id if sec else None
                existing.display_faculty_code = f_disp
                existing.session_type = stype
                existing.weekly_hours = hrs
                existing.sessions_per_week = hrs
                existing.faculty_workload_hours = 0 if fac is None else hrs
                existing.preferred_periods_json = pref_json
                existing.active = True
                existing.verification_status = "CONFIRMED"
                existing.notes = asgn.notes or existing.notes
            else:
                db.add(
                    TeachingRequirement(
                        term_id=term_id,
                        load_row_id=None,
                        faculty_id=fac.id if fac else None,
                        secondary_faculty_id=sec.id if sec else None,
                        display_faculty_code=f_disp,
                        attribution_status="CONFIRMED",
                        verification_status="CONFIRMED",
                        source_type=source_type,
                        subject_id=subj.id,
                        division_id=div.id,
                        session_type=stype,
                        target_group_ids_json="[]",
                        target_group_labels="ALL",
                        weekly_hours=hrs,
                        session_block_size=1,
                        sessions_per_week=hrs,
                        faculty_workload_hours=0 if fac is None else hrs,
                        priority_tier=1 if subj.is_compulsory else 2,
                        preferred_periods_json=pref_json,
                        active=True,
                        notes=asgn.notes or f"Added via Subject & Curriculum Manager",
                    )
                )

        if asgn.pr_hours > 0:
            div_batches = [g for g in groups_by_div.get(div.id, []) if g.group_type == "FIXED_BATCH" or g.subject_id == subj.id or g.name in asgn.batch_names]
            if asgn.batch_names:
                chosen = [g for g in div_batches if g.name in asgn.batch_names]
            else:
                chosen = [g for g in div_batches if g.group_type == "FIXED_BATCH"][:3] or div_batches[:3]
            gids = [g.id for g in chosen]
            glabels = ",".join(g.name for g in chosen) if chosen else "ALL"
            existing_pr = (
                db.query(TeachingRequirement)
                .filter(
                    TeachingRequirement.term_id == term_id,
                    TeachingRequirement.subject_id == subj.id,
                    TeachingRequirement.division_id == div.id,
                    TeachingRequirement.session_type == "PRACTICAL",
                )
                .first()
            )
            bsize = max(1, min(2, asgn.pr_block_size or 2))
            if existing_pr:
                existing_pr.faculty_id = fac.id if fac else None
                existing_pr.display_faculty_code = f_disp
                existing_pr.target_group_ids_json = json.dumps(gids)
                existing_pr.target_group_labels = glabels
                existing_pr.weekly_hours = asgn.pr_hours
                existing_pr.session_block_size = bsize
                existing_pr.sessions_per_week = max(1, asgn.pr_hours // bsize)
                existing_pr.faculty_workload_hours = 0 if fac is None else asgn.pr_hours * max(1, len(gids))
                existing_pr.preferred_periods_json = pref_json
                existing_pr.active = True
            else:
                db.add(
                    TeachingRequirement(
                        term_id=term_id,
                        load_row_id=None,
                        faculty_id=fac.id if fac else None,
                        display_faculty_code=f_disp,
                        attribution_status="CONFIRMED",
                        verification_status="CONFIRMED",
                        source_type=source_type,
                        subject_id=subj.id,
                        division_id=div.id,
                        session_type="PRACTICAL",
                        target_group_ids_json=json.dumps(gids),
                        target_group_labels=glabels,
                        weekly_hours=asgn.pr_hours,
                        session_block_size=bsize,
                        sessions_per_week=max(1, asgn.pr_hours // bsize),
                        faculty_workload_hours=0 if fac is None else asgn.pr_hours * max(1, len(gids)),
                        priority_tier=1 if subj.is_compulsory else 2,
                        preferred_periods_json=pref_json,
                        active=True,
                        notes=asgn.notes or "Practical component added via Subject & Curriculum Manager",
                    )
                )


def create_subject_curriculum(
    db: Session,
    term_id: int,
    payload: SubjectCreateRequest,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    """Create a configurable subject, tutorial, or training/activity across multiple sections."""
    code = payload.code.strip().upper()
    existing = db.query(Subject).filter(Subject.term_id == term_id, Subject.code == code).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Subject code '{code}' already exists in this term.")

    sum_th = max((a.lec_hours for a in payload.assignments), default=0)
    sum_pr = max((a.pr_hours for a in payload.assignments), default=0)
    sum_tut = max((a.tut_hours for a in payload.assignments), default=0)

    subj = Subject(
        term_id=term_id,
        code=code,
        name=payload.name.strip(),
        short_name=payload.short_name.strip(),
        year_level=payload.year_level.strip().upper(),
        category=payload.category.strip().upper(),
        subject_kind=payload.subject_kind.strip().upper(),
        batch_scheduling_mode=(payload.batch_scheduling_mode or "COORDINATED").strip().upper(),
        is_compulsory=payload.is_compulsory,
        is_archived=False,
        syllabus_th_hours=sum_th or None,
        syllabus_pr_hours=sum_pr or None,
        syllabus_tut_hours=sum_tut or None,
        preferred_periods_json=json.dumps(payload.preferred_periods),
        division_scope_json=json.dumps([a.division_id for a in payload.assignments]),
        notes=payload.notes,
    )
    db.add(subj)
    db.flush()

    for rank, rid in enumerate(payload.eligible_room_ids, start=1):
        db.add(
            SubjectRoomPreference(
                term_id=term_id,
                subject_id=subj.id,
                subject_keyword=subj.name,
                room_id=rid,
                priority_rank=rank,
                is_required=(rank == 1),
                source="SUBJECT_MANAGER",
            )
        )

    if payload.assignments:
        _apply_division_assignments(db, term_id, subj, payload.assignments, payload.preferred_periods)

    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="CREATE_SUBJECT_CURRICULUM",
            entity_type="Subject",
            entity_id=str(subj.id),
            details_json=json.dumps({"code": code, "name": subj.name, "kind": subj.subject_kind}),
        )
    )
    db.commit()
    return {
        "subject_id": subj.id,
        "code": subj.code,
        "capacity_impact": calculate_capacity_impact(db, term_id),
    }


def update_subject_curriculum(
    db: Session,
    subject_id: int,
    payload: SubjectUpdateRequest,
    *,
    actor_username: str,
    actor_role: str,
) -> dict:
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found")

    if payload.name is not None:
        subj.name = payload.name.strip()
    if payload.short_name is not None:
        subj.short_name = payload.short_name.strip()
    if payload.year_level is not None:
        subj.year_level = payload.year_level.strip().upper()
    if payload.subject_kind is not None:
        subj.subject_kind = payload.subject_kind.strip().upper()
    if payload.batch_scheduling_mode is not None:
        subj.batch_scheduling_mode = payload.batch_scheduling_mode.strip().upper()
    if payload.category is not None:
        subj.category = payload.category.strip().upper()
    if payload.is_compulsory is not None:
        subj.is_compulsory = payload.is_compulsory
    if payload.preferred_periods is not None:
        subj.preferred_periods_json = json.dumps(payload.preferred_periods)
    if payload.notes is not None:
        subj.notes = payload.notes

    if payload.eligible_room_ids is not None:
        db.query(SubjectRoomPreference).filter(SubjectRoomPreference.subject_id == subj.id).delete()
        for rank, rid in enumerate(payload.eligible_room_ids, start=1):
            db.add(
                SubjectRoomPreference(
                    term_id=subj.term_id,
                    subject_id=subj.id,
                    subject_keyword=subj.name,
                    room_id=rid,
                    priority_rank=rank,
                    is_required=(rank == 1),
                    source="SUBJECT_MANAGER",
                )
            )

    if payload.assignments is not None:
        _apply_division_assignments(
            db,
            subj.term_id,
            subj,
            payload.assignments,
            payload.preferred_periods or json.loads(subj.preferred_periods_json or "[]"),
        )

    db.add(
        AuditLog(
            term_id=subj.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="UPDATE_SUBJECT_CURRICULUM",
            entity_type="Subject",
            entity_id=str(subj.id),
            details_json=json.dumps({"name": subj.name}),
        )
    )
    db.commit()
    return {"subject_id": subj.id, "capacity_impact": calculate_capacity_impact(db, subj.term_id)}


def archive_subject_curriculum(
    db: Session,
    subject_id: int,
    *,
    unarchive: bool = False,
    actor_username: str,
    actor_role: str,
) -> dict:
    """Archive subject from active palette/future scheduling without deleting historical ScheduledSession rows."""
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found")
    subj.is_archived = not unarchive
    db.query(TeachingRequirement).filter(TeachingRequirement.subject_id == subj.id).update({"active": unarchive})
    db.add(
        AuditLog(
            term_id=subj.term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="UNARCHIVE_SUBJECT" if unarchive else "ARCHIVE_SUBJECT",
            entity_type="Subject",
            entity_id=str(subj.id),
            details_json=json.dumps({"code": subj.code, "is_archived": subj.is_archived}),
        )
    )
    db.commit()
    return {"subject_id": subj.id, "is_archived": subj.is_archived}


def get_builder_palette(db: Session, term_id: int, version_id: int | None = None) -> dict:
    """Build categorized draggable palette items with live remaining weekly hour tracking."""
    subjects = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term_id).all()}
    divisions = {d.id: d for d in db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).all()}
    groups = {g.id: g for g in db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id, PracticalGroup.active.is_(True)).all()}
    reqs = db.query(TeachingRequirement).filter(
        TeachingRequirement.term_id == term_id,
        TeachingRequirement.active.is_(True),
        TeachingRequirement.is_excluded.is_(False),
    ).order_by(TeachingRequirement.division_id, TeachingRequirement.subject_id, TeachingRequirement.id).all()

    sched_by_req: dict[int, int] = defaultdict(int)
    sched_by_req_group: dict[tuple[int, int | None], int] = defaultdict(int)
    sched_by_subj_div_type: dict[tuple[int, int, str], int] = defaultdict(int)
    if version_id is not None:
        for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all():
            if s.requirement_id:
                sched_by_req[s.requirement_id] += s.duration_periods
                sched_by_req_group[(s.requirement_id, s.practical_group_id)] += s.duration_periods
            if s.subject_id:
                sched_by_subj_div_type[(s.subject_id, s.division_id, s.session_type)] += s.duration_periods

    categories: dict[str, list[dict]] = {
        "THEORY": [],
        "PRACTICAL": [],
        "TUTORIAL": [],
        "TRAINING": [],
        "SPECIAL": [],
        "INSTITUTIONAL": [],
    }

    # Merge split-faculty batch practicals of same (division_id, subject_id) into a single coordinated practical card,
    # while keeping individual requirement_ids inside sibling_requirement_ids!
    prac_grouped: dict[tuple[int, int], list[TeachingRequirement]] = defaultdict(list)

    for r in reqs:
        if r.division_id is None or r.division_id not in divisions:
            continue
        subj = subjects.get(r.subject_id)
        if not subj or getattr(subj, "is_archived", False):
            continue
        if r.session_type == "PRACTICAL":
            prac_grouped[(r.division_id, r.subject_id)].append(r)
            continue

        skind = (getattr(subj, "subject_kind", "REGULAR") or "REGULAR").upper()
        if skind == "TRAINING" or r.session_type == "TRAINING":
            cat_key = "TRAINING"
        elif r.session_type == "TUTORIAL" or skind == "TUTORIAL":
            cat_key = "TUTORIAL"
        elif skind in ("SPECIAL", "PROJECT") or r.session_type in ("PROJECT", "SPECIAL"):
            cat_key = "SPECIAL"
        elif skind == "ACTIVITY" or r.session_type == "ACTIVITY":
            cat_key = "INSTITUTIONAL"
        else:
            cat_key = "THEORY"

        req_hrs = r.weekly_hours
        alloc_hrs = sched_by_req.get(r.id, 0)
        rem_hrs = req_hrs - alloc_hrs
        categories[cat_key].append(
            {
                "palette_key": f"req_{r.id}",
                "requirement_id": r.id,
                "sibling_requirement_ids": [r.id],
                "division_id": r.division_id,
                "division_name": divisions[r.division_id].name,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_name": subj.name,
                "subject_short_name": subj.short_name,
                "session_type": r.session_type,
                "category": cat_key,
                "faculty_id": r.faculty_id,
                "faculty_code": r.display_faculty_code,
                "block_size": 1,
                "batches": [],
                "required_hours": req_hrs,
                "allocated_hours": alloc_hrs,
                "remaining_hours": rem_hrs,
                "completed": alloc_hrs >= req_hrs,
                "over_allocated": alloc_hrs > req_hrs,
                "preferred_periods": json.loads(getattr(r, "preferred_periods_json", "[]") or "[]"),
            }
        )

    for (div_id, subj_id), rlist in sorted(prac_grouped.items()):
        subj = subjects[subj_id]
        div = divisions[div_id]
        bmode = (getattr(subj, "batch_scheduling_mode", "COORDINATED") or "COORDINATED").upper()
        if bmode == "INDEPENDENT":
            for rr in rlist:
                gids = json.loads(rr.target_group_ids_json or "[]")
                grp_pairs = [(gid, groups[gid].name) for gid in gids if gid in groups] or [(None, "ALL")]
                for gid, bname in grp_pairs:
                    alloc_hrs = (
                        sched_by_req.get(rr.id, 0)
                        if gid is None
                        else sched_by_req_group.get((rr.id, gid), 0)
                    )
                    req_hrs = rr.weekly_hours
                    categories["PRACTICAL"].append(
                        {
                            "palette_key": f"prac_{div_id}_{subj_id}_{gid or 'all'}",
                            "requirement_id": rr.id,
                            "sibling_requirement_ids": [rr.id],
                            "division_id": div_id,
                            "division_name": div.name,
                            "subject_id": subj.id,
                            "subject_code": subj.code,
                            "subject_name": subj.name,
                            "subject_short_name": subj.short_name,
                            "session_type": "PRACTICAL",
                            "category": "PRACTICAL",
                            "faculty_id": rr.faculty_id,
                            "faculty_code": rr.display_faculty_code,
                            "block_size": rr.session_block_size or 2,
                            "batches": [bname],
                            "practical_group_id": gid,
                            "practical_group_name": bname,
                            "batch_scheduling_mode": "INDEPENDENT",
                            "place_coordinated_default": False,
                            "required_hours": req_hrs,
                            "allocated_hours": alloc_hrs,
                            "remaining_hours": req_hrs - alloc_hrs,
                            "total_batch_required_hours": req_hrs,
                            "total_batch_allocated_hours": alloc_hrs,
                            "completed": alloc_hrs >= req_hrs,
                            "over_allocated": alloc_hrs > req_hrs,
                            "preferred_periods": json.loads(getattr(rr, "preferred_periods_json", "[]") or "[]"),
                        }
                    )
            continue

        batch_names: list[str] = []
        batch_items: list[dict] = []
        fac_codes: list[str] = []
        total_req_batch_hrs = 0
        total_alloc_batch_hrs = 0
        for rr in rlist:
            gids = json.loads(rr.target_group_ids_json or "[]")
            for gid in gids:
                if gid in groups:
                    bname = groups[gid].name
                    batch_names.append(bname)
                    b_alloc = sched_by_req_group.get((rr.id, gid), 0)
                    batch_items.append(
                        {
                            "requirement_id": rr.id,
                            "practical_group_id": gid,
                            "practical_group_name": bname,
                            "faculty_id": rr.faculty_id,
                            "faculty_code": rr.display_faculty_code,
                            "required_hours": rr.weekly_hours,
                            "allocated_hours": b_alloc,
                        }
                    )
            if rr.display_faculty_code not in fac_codes:
                fac_codes.append(rr.display_faculty_code)
            total_req_batch_hrs += rr.weekly_hours * max(1, len(gids))
            total_alloc_batch_hrs += sched_by_req.get(rr.id, 0)

        primary = rlist[0]
        bcount = max(1, len(batch_names))
        class_req_hrs = max((rr.weekly_hours for rr in rlist), default=2)
        # Class-level practical block hours represented cleanly alongside total batch-hours
        class_alloc_hrs = total_alloc_batch_hrs // bcount if total_alloc_batch_hrs else 0
        categories["PRACTICAL"].append(
            {
                "palette_key": f"prac_{div_id}_{subj_id}",
                "requirement_id": primary.id,
                "sibling_requirement_ids": [rr.id for rr in rlist],
                "division_id": div_id,
                "division_name": div.name,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_name": subj.name,
                "subject_short_name": subj.short_name,
                "session_type": "PRACTICAL",
                "category": "PRACTICAL",
                "faculty_id": primary.faculty_id,
                "faculty_code": " / ".join(fac_codes),
                "block_size": primary.session_block_size or 2,
                "batches": batch_names,
                "batch_items": batch_items,
                "batch_scheduling_mode": "COORDINATED",
                "place_coordinated_default": True,
                "required_hours": class_req_hrs,
                "allocated_hours": class_alloc_hrs,
                "remaining_hours": class_req_hrs - class_alloc_hrs,
                "total_batch_required_hours": total_req_batch_hrs,
                "total_batch_allocated_hours": total_alloc_batch_hrs,
                "completed": total_alloc_batch_hrs >= total_req_batch_hrs,
                "over_allocated": total_alloc_batch_hrs > total_req_batch_hrs,
                "preferred_periods": json.loads(getattr(primary, "preferred_periods_json", "[]") or "[]"),
            }
        )

    # Include institutional activity quick blocks (available across classes)
    institutional_presets = [
        ("INST_CULTURAL", "CULTURAL ACTIVITY", "Cultural Activity"),
        ("INST_SPORTS", "SPORTS ACTIVITY", "Sports Activity"),
        ("INST_PRACTICE", "PRACTICE TEST", "Practice Test"),
        ("INST_TG", "TG MEET", "TG Meet"),
        ("INST_ZERO", "ZERO PERIOD", "Zero Period"),
    ]
    for pcode, pshort, pname in institutional_presets:
        categories["INSTITUTIONAL"].append(
            {
                "palette_key": pcode,
                "requirement_id": None,
                "sibling_requirement_ids": [],
                "division_id": None,
                "division_name": "ALL",
                "subject_id": None,
                "subject_code": pcode,
                "subject_name": pname,
                "subject_short_name": pshort,
                "session_type": "ACTIVITY",
                "category": "INSTITUTIONAL",
                "faculty_id": None,
                "faculty_code": "NONE",
                "block_size": 1,
                "batches": [],
                "required_hours": 0,
                "allocated_hours": 0,
                "remaining_hours": 0,
                "completed": False,
                "over_allocated": False,
                "preferred_periods": [7],
            }
        )

    return {"categories": categories, "capacity_impact": calculate_capacity_impact(db, term_id)}
