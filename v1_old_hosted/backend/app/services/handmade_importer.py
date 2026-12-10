"""General Excel parser & non-destructive importer for handmade master timetables (V17 Parts 1 & 5)."""
from __future__ import annotations

import io
import json
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.engine.contracts import SolverConfig, SolverSessionSnapshot
from app.engine.validator import compute_unscheduled_items, validate_schedule
from app.models.academic import (
    Division,
    Faculty,
    PracticalGroup,
    Room,
    Subject,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduleVersion, ScheduledSession
from app.models.system import AuditLog
from app.schemas import HandmadeImportCommitRequest, HandmadeImportMappingItem
from app.services.scheduler_bridge import build_solver_input_from_db

DAYS_MAP = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

# Canonical subject abbreviation hints mapped against DB Subject.short_name (context-aware by year_level)
COMMON_ABBR_ALIASES: dict[tuple[str, str | None], str] = {
    ("CE", "SE"): "COMM",
    ("COMM", "SE"): "COMM",
    ("OOP", "SE"): "OOPS",
    ("OOPS", "SE"): "OOPS",
    ("CS", "SE"): "CS",
    ("SS", "SE"): "SS",
    ("EA", "SE"): "EA",
    ("PM", "SE"): "PM",
    ("ESDL", "SE"): "ESDL",
    ("ESD", "SE"): "ESD",
    ("MAR", "SE"): "MAR",
    ("ESD", "TE"): "ESD-TE",
    ("ESD-TE", "TE"): "ESD-TE",
    ("BCS", "TE"): "BCS",
    ("DBM", "TE"): "DBMS",
    ("DBMS", "TE"): "DBMS",
    ("IIOT", "TE"): "IIOT",
    ("NCS", "TE"): "NCS",
    ("MP", "TE"): "MP",
    ("SBTM", "TE"): "SBT",
    ("SBT", "TE"): "SBT",
    ("FOC", "BE"): "FOC",
    ("MC", "BE"): "MC",
    ("DM", "BE"): "DM-DBM",
    ("DBM", "BE"): "DM-DBM",
    ("DM-DBM", "BE"): "DM-DBM",
    ("I&E", "BE"): "IE",
    ("IE", "BE"): "IE",
    ("PP", "BE"): "PROJ-II",
    ("PROJ-II", "BE"): "PROJ-II",
}

PRAC_LINE_RE = re.compile(
    r"^(SA[123]|SB[123]|TA[123]|TB[123]|B[123]|BE-[A-Z]+-G\d+)\s*:\s*(.+)$",
    re.IGNORECASE,
)
BATCH_SPLIT_RE = re.compile(
    r"(?:^|(?<=\s))(?=(?:SA[123]|SB[123]|TA[123]|TB[123]|B[123]|BE-[A-Z]+-G\d+)\s*:)",
    re.IGNORECASE,
)

# Bounded in-memory preview store keyed by preview_id
_PREVIEW_CACHE: dict[str, dict] = {}


def _norm_div_cell(raw: str) -> tuple[str | None, str | None]:
    txt = re.sub(r"\s+", " ", raw.strip())
    m = re.match(r"^(SE[\s\-]*[AB]|TE[\s\-]*[AB]|BE)(?:\s*-\s*(\d{3}A?))?$", txt, re.IGNORECASE)
    if not m:
        return None, None
    d = re.sub(r"\s+", "-", m.group(1).upper()).replace("--", "-")
    return d, m.group(2).upper() if m.group(2) else None


def _parse_prac_token(tok: str) -> dict | None:
    tok = tok.strip()
    m = PRAC_LINE_RE.match(tok)
    if not m:
        return None
    batch = m.group(1).strip().upper()
    rest = re.sub(r"\s*\[PROV\]\s*", "", m.group(2).strip(), flags=re.IGNORECASE)
    room_m = re.match(r"^(.+?)[-_](\d{3}A?)$", rest, re.IGNORECASE)
    body, room = (room_m.group(1).strip(), room_m.group(2).strip().upper()) if room_m else (rest, None)
    if "_" in body:
        subj, fac = body.rsplit("_", 1)
    elif "-" in body:
        subj, fac = body.rsplit("-", 1)
    else:
        subj, fac = body, ""
    return {
        "batch": batch,
        "subj": subj.strip(),
        "fac": fac.strip().upper(),
        "room": room,
        "raw": tok,
    }


def parse_master_workbook_bytes(content: bytes, filename: str = "workbook.xlsx") -> dict:
    """Parse handmade or generated master timetable Excel workbook without altering placements."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    parsed_entries: list[dict] = []
    sheet_summaries: list[dict] = []
    legends_subj: dict[str, str] = {}
    legends_fac: dict[str, str] = {}

    for sname in wb.sheetnames:
        ws = wb[sname]
        if ws.sheet_state != "visible":
            continue

        # Locate legend rows if present (Subject | Name of Subject ... Initials | Name of faculty)
        for r in range(1, min(ws.max_row + 1, 120)):
            a_val = str(ws.cell(r, 1).value or "").strip()
            g_val = str(ws.cell(r, 7).value or "").strip()
            if a_val.lower() == "subject":
                continue
            b_val = str(ws.cell(r, 2).value or "").strip()
            h_val = str(ws.cell(r, 8).value or "").strip()
            if a_val and b_val and len(a_val) <= 14 and not _norm_div_cell(b_val)[0] and a_val.lower() not in DAYS_MAP:
                if r >= 30:
                    legends_subj[a_val] = b_val
            if g_val and h_val and len(g_val) <= 10 and r >= 30 and g_val.lower() != "initials":
                legends_fac[g_val] = h_val

        # Identify header row with Time / Class / periods
        header_row = None
        for r in range(1, min(ws.max_row + 1, 20)):
            row_txts = [str(ws.cell(r, c).value or "").strip().lower() for c in range(1, min(ws.max_column + 1, 16))]
            if "class" in row_txts or any("8.45" in t or "8:45" in t or "p1" == t for t in row_txts):
                header_row = r
                break
        if header_row is None:
            continue

        # Map column index -> Period 1..7 (skipping BREAK columns)
        col_to_period: dict[int, int] = {}
        period_timings: dict[int, str] = {}
        p_idx = 1
        for c in range(3, min(ws.max_column + 1, 16)):
            hv = re.sub(r"\s+", " ", str(ws.cell(header_row, c).value or "").strip())
            hv_low = hv.lower()
            if not hv:
                # Might be merged subheader; inspect row+1
                hv2 = re.sub(r"\s+", " ", str(ws.cell(header_row + 1, c).value or "").strip())
                hv = hv2
                hv_low = hv2.lower()
            if not hv:
                continue
            if "break" in hv_low or hv_low.replace(" ", "") == "break":
                continue
            if p_idx <= 7:
                col_to_period[c] = p_idx
                period_timings[p_idx] = hv
                p_idx += 1

        if not col_to_period:
            continue

        merge_span = {
            (rng.min_row, rng.min_col): (rng.max_row - rng.min_row + 1, rng.max_col - rng.min_col + 1)
            for rng in ws.merged_cells.ranges
        }

        cur_day_idx: int | None = None
        sheet_count = 0
        for r in range(header_row + 1, min(ws.max_row + 1, 120)):
            a_raw = str(ws.cell(r, 1).value or "").strip()
            a_low = a_raw.lower()
            if a_low in DAYS_MAP:
                cur_day_idx = DAYS_MAP[a_low]
            b_raw = str(ws.cell(r, 2).value or "").strip()
            if a_low.startswith("subject") or b_raw.lower().startswith("name of subject") or a_raw.startswith("_"):
                break
            div_name, home_room = _norm_div_cell(b_raw)
            if cur_day_idx is None or not div_name:
                continue

            max_c = max(col_to_period)
            c = 3
            while c <= max_c:
                if c not in col_to_period:
                    c += 1
                    continue
                _, sc = merge_span.get((r, c), (1, 1))
                # Determine covered periods inside merged horizontal span (excluding BREAK cols)
                covered_ps = [col_to_period[cc] for cc in range(c, c + sc) if cc in col_to_period]
                dur = len(covered_ps) if covered_ps else 1
                p_start = col_to_period[c]
                raw_val = ws.cell(r, c).value
                if raw_val is not None and str(raw_val).strip():
                    txt_clean = str(raw_val).strip()
                    txt_one = re.sub(r"\s+", " ", txt_clean)
                    # Try multi-batch practical parse
                    lines = [ln.strip() for ln in txt_clean.splitlines() if ln.strip()]
                    prac_items: list[dict] = []
                    if len(lines) > 1 or any(PRAC_LINE_RE.match(ln) for ln in lines):
                        for ln in lines:
                            parts = BATCH_SPLIT_RE.split(ln)
                            for part in parts:
                                parsed_it = _parse_prac_token(part)
                                if parsed_it:
                                    prac_items.append(parsed_it)
                    else:
                        parts = BATCH_SPLIT_RE.split(txt_one)
                        for part in parts:
                            parsed_it = _parse_prac_token(part)
                            if parsed_it:
                                prac_items.append(parsed_it)

                    if prac_items:
                        parsed_cell = {
                            "sheet": sname,
                            "day_of_week": cur_day_idx,
                            "day_name": DAY_NAMES[cur_day_idx],
                            "division_name": div_name,
                            "home_room": home_room,
                            "start_period": p_start,
                            "duration_periods": max(1, min(2, dur)),
                            "kind": "PRACTICAL",
                            "raw_text": txt_one,
                            "items": prac_items,
                        }
                    else:
                        # Single cell: check Subject(FAC)-SEC [PROV] or P7/Special Activity
                        clean_tok = re.sub(r"\s*\[PROV\]\s*", "", txt_one, flags=re.IGNORECASE)
                        is_prov = "[prov]" in txt_one.lower()
                        m = re.match(r"^([A-Za-z0-9\-&]+)\s*\(([^)]+)\)(?:-([AB]|BE))?$", clean_tok)
                        if m:
                            subj_abbr = m.group(1).strip()
                            fac_code = m.group(2).strip().upper()
                            kind = "THEORY"
                        else:
                            subj_abbr = txt_one
                            # Normalize Aptitude training-A / -B to base label Aptitude training
                            subj_abbr = re.sub(r"-(A|B)$", "", subj_abbr, flags=re.IGNORECASE).strip()
                            fac_code = ""
                            kind = "ACTIVITY"
                        parsed_cell = {
                            "sheet": sname,
                            "day_of_week": cur_day_idx,
                            "day_name": DAY_NAMES[cur_day_idx],
                            "division_name": div_name,
                            "home_room": home_room,
                            "start_period": p_start,
                            "duration_periods": max(1, min(2, dur)),
                            "kind": kind,
                            "subject_abbr": subj_abbr,
                            "faculty_code": fac_code,
                            "is_provisional": is_prov,
                            "raw_text": txt_one,
                            "items": [],
                        }
                    parsed_entries.append(parsed_cell)
                    sheet_count += 1
                c += max(1, sc)

        sheet_summaries.append({
            "sheet_name": sname,
            "periods": period_timings,
            "entry_count": sheet_count,
        })

    return {
        "filename": filename,
        "sheets": sheet_summaries,
        "entries": parsed_entries,
        "subject_legend": legends_subj,
        "faculty_legend": legends_fac,
    }


def _year_level_for_div(div_name: str) -> str:
    if div_name.startswith("SE"):
        return "SE"
    if div_name.startswith("TE"):
        return "TE"
    if div_name.startswith("BE"):
        return "BE"
    return "ALL"


def _resolve_subject_candidate(
    raw_abbr: str,
    div_name: str,
    subjects: list[Subject],
) -> tuple[Subject | None, str]:
    """Match an extracted abbreviation to an existing DB Subject cleanly."""
    clean = raw_abbr.strip()
    yl = _year_level_for_div(div_name)
    up = clean.upper()

    # 1. Exact short_name or name match within the same year_level first
    for s in subjects:
        if s.year_level == yl and (s.short_name.upper() == up or s.name.upper() == up):
            return s, "EXACT"

    # 2. Year-scoped alias map BEFORE generic short_name fallback (prevents TE 'ESD' matching SE's ESD!)
    alias = COMMON_ABBR_ALIASES.get((up, yl))
    if alias:
        for s in subjects:
            if s.year_level == yl and s.short_name.upper() == alias.upper():
                return s, "ALIAS"
        for s in subjects:
            if s.short_name.upper() == alias.upper():
                return s, "ALIAS"

    # 3. Generic cross-year match / generic alias fallback
    for s in subjects:
        if s.short_name.upper() == up or s.name.upper() == up:
            return s, "EXACT"
    alias_any = COMMON_ABBR_ALIASES.get((up, None))
    if alias_any:
        for s in subjects:
            if s.short_name.upper() == alias_any.upper():
                return s, "ALIAS"

    return None, "UNMAPPED"


def _build_snapshots_from_parsed(
    db: Session,
    term_id: int,
    parsed: dict,
    mapping_overrides: dict[str, HandmadeImportMappingItem] | None = None,
) -> tuple[list[SolverSessionSnapshot], list[dict], dict]:
    """Convert parsed workbook entries into SolverSessionSnapshot list without rearranging slots."""
    divisions = {d.name: d for d in db.query(Division).filter(Division.term_id == term_id, Division.active.is_(True)).all()}
    rooms = {r.code.upper(): r for r in db.query(Room).filter(Room.active.is_(True)).all()}
    faculty_map = {f.code.upper(): f for f in db.query(Faculty).filter(Faculty.term_id == term_id, Faculty.active.is_(True)).all()}
    subjects = db.query(Subject).filter(Subject.term_id == term_id).all()
    groups = db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id, PracticalGroup.active.is_(True)).all()
    reqs = db.query(TeachingRequirement).filter(TeachingRequirement.term_id == term_id, TeachingRequirement.active.is_(True)).all()

    group_by_div_name: dict[tuple[int, str], PracticalGroup] = {}
    for g in groups:
        group_by_div_name[(g.division_id, g.name.upper())] = g

    reqs_by_key: dict[tuple[int, int, str], list[TeachingRequirement]] = defaultdict(list)
    for r in reqs:
        if r.division_id:
            reqs_by_key[(r.division_id, r.subject_id, r.session_type)].append(r)

    overrides = {k.upper(): v for k, v in (mapping_overrides or {}).items()}
    subj_by_id = {s.id: s for s in subjects}

    snapshots: list[SolverSessionSnapshot] = []
    detected_mappings: dict[tuple[str, str], dict] = {}

    for entry in parsed["entries"]:
        div = divisions.get(entry["division_name"])
        if not div:
            continue
        home_room_id = div.home_classroom_id or (rooms[entry["home_room"]].id if entry.get("home_room") in rooms else None)
        if home_room_id is None and rooms:
            home_room_id = next(iter(rooms.values())).id
        home_room_code = next((r.code for r in rooms.values() if r.id == home_room_id), entry.get("home_room") or "")

        if entry["kind"] == "PRACTICAL":
            sync_uid = f"imp_{uuid.uuid4().hex[:8]}"
            for it in entry["items"]:
                raw_abbr = it["subj"]
                ov = overrides.get(raw_abbr.upper())
                matched_subj: Subject | None = None
                match_status = "UNMAPPED"
                if ov and ov.action == "MAP" and ov.subject_id and ov.subject_id in subj_by_id:
                    matched_subj = subj_by_id[ov.subject_id]
                    match_status = "USER_MAPPED"
                elif ov and ov.action == "ACTIVITY_KEEP":
                    matched_subj = None
                    match_status = "ACTIVITY_KEEP"
                else:
                    matched_subj, match_status = _resolve_subject_candidate(raw_abbr, div.name, subjects)

                mkey = (raw_abbr, div.year_level)
                if mkey not in detected_mappings:
                    detected_mappings[mkey] = {
                        "raw_abbr": raw_abbr,
                        "sample_division": div.name,
                        "year_level": div.year_level,
                        "kind": "PRACTICAL",
                        "in_legend": raw_abbr in parsed.get("subject_legend", {}),
                        "suggested_subject_id": matched_subj.id if matched_subj else None,
                        "suggested_subject_name": matched_subj.name if matched_subj else raw_abbr,
                        "suggested_short_name": matched_subj.short_name if matched_subj else raw_abbr,
                        "match_status": match_status,
                        "occurrences": 0,
                    }
                detected_mappings[mkey]["occurrences"] += entry["duration_periods"]

                fac = faculty_map.get(it["fac"].upper()) if it["fac"] else None
                rm = rooms.get(it["room"].upper()) if it["room"] else None
                room_id = rm.id if rm else home_room_id
                room_code = rm.code if rm else home_room_code
                grp = group_by_div_name.get((div.id, it["batch"].upper()))

                req_id = None
                if matched_subj:
                    cands = reqs_by_key.get((div.id, matched_subj.id, "PRACTICAL"), [])
                    if grp:
                        for c_req in cands:
                            if grp.id in json.loads(c_req.target_group_ids_json or "[]"):
                                req_id = c_req.id
                                break
                    if req_id is None and fac:
                        for c_req in cands:
                            if c_req.faculty_id == fac.id:
                                req_id = c_req.id
                                break
                    if req_id is None and cands and grp is None:
                        req_id = cands[0].id

                snapshots.append(
                    SolverSessionSnapshot(
                        requirement_id=req_id,
                        faculty_id=fac.id if fac else None,
                        display_faculty_code=fac.code if fac else (it["fac"] or "UNASSIGNED"),
                        subject_id=matched_subj.id if matched_subj else None,
                        subject_name=matched_subj.name if matched_subj else raw_abbr,
                        subject_short_name=matched_subj.short_name if matched_subj else raw_abbr,
                        division_id=div.id,
                        division_name=div.name,
                        practical_group_id=grp.id if grp else None,
                        practical_group_name=grp.name if grp else it["batch"],
                        room_id=room_id,
                        room_code=room_code,
                        day_of_week=entry["day_of_week"],
                        start_period=entry["start_period"],
                        duration_periods=entry["duration_periods"],
                        session_type="PRACTICAL",
                        is_locked=False,
                        sync_group_id=sync_uid,
                        custom_label=None if matched_subj else raw_abbr,
                    )
                )
        else:
            raw_abbr = entry["subject_abbr"]
            ov = overrides.get(raw_abbr.upper())
            matched_subj = None
            match_status = "UNMAPPED"
            if ov and ov.action == "MAP" and ov.subject_id and ov.subject_id in subj_by_id:
                matched_subj = subj_by_id[ov.subject_id]
                match_status = "USER_MAPPED"
            elif ov and ov.action == "ACTIVITY_KEEP":
                matched_subj = None
                match_status = "ACTIVITY_KEEP"
            else:
                matched_subj, match_status = _resolve_subject_candidate(raw_abbr, div.name, subjects)

            # Standard P7 organizational activities are known even when no Subject row is needed
            is_standard_p7 = entry["start_period"] == 7 and entry["kind"] == "ACTIVITY"
            if not is_standard_p7:
                mkey = (raw_abbr, div.year_level)
                if mkey not in detected_mappings:
                    detected_mappings[mkey] = {
                        "raw_abbr": raw_abbr,
                        "sample_division": div.name,
                        "year_level": div.year_level,
                        "kind": entry["kind"],
                        "in_legend": raw_abbr in parsed.get("subject_legend", {}),
                        "suggested_subject_id": matched_subj.id if matched_subj else None,
                        "suggested_subject_name": matched_subj.name if matched_subj else raw_abbr,
                        "suggested_short_name": matched_subj.short_name if matched_subj else raw_abbr,
                        "match_status": match_status,
                        "occurrences": 0,
                    }
                detected_mappings[mkey]["occurrences"] += entry["duration_periods"]

            fac_txt = entry.get("faculty_code", "")
            fac = faculty_map.get(fac_txt.upper()) if fac_txt and "/" not in fac_txt else None
            sec_fac = None
            if "/" in fac_txt:
                fparts = [p.strip().upper() for p in fac_txt.split("/") if p.strip()]
                if fparts and fparts[0] in faculty_map:
                    fac = faculty_map[fparts[0]]
                if len(fparts) > 1 and fparts[1] in faculty_map:
                    sec_fac = faculty_map[fparts[1]]

            sess_type = "PROJECT" if (matched_subj and "PROJ" in matched_subj.code.upper()) else ("THEORY" if entry["kind"] == "THEORY" else "ACTIVITY")
            req_id = None
            if matched_subj:
                th_cands = reqs_by_key.get((div.id, matched_subj.id, sess_type), []) or reqs_by_key.get((div.id, matched_subj.id, "TUTORIAL"), [])
                if fac:
                    for c_req in th_cands:
                        if c_req.faculty_id == fac.id or c_req.secondary_faculty_id == fac.id:
                            req_id = c_req.id
                            break
                if req_id is None and th_cands:
                    req_id = th_cands[0].id

            snapshots.append(
                SolverSessionSnapshot(
                    requirement_id=req_id,
                    faculty_id=fac.id if fac else None,
                    secondary_faculty_id=sec_fac.id if sec_fac else None,
                    display_faculty_code=fac_txt or (fac.code if fac else "NONE"),
                    subject_id=matched_subj.id if matched_subj else None,
                    subject_name=matched_subj.name if matched_subj else raw_abbr,
                    subject_short_name=matched_subj.short_name if matched_subj else raw_abbr,
                    division_id=div.id,
                    division_name=div.name,
                    room_id=home_room_id,
                    room_code=home_room_code,
                    day_of_week=entry["day_of_week"],
                    start_period=entry["start_period"],
                    duration_periods=entry["duration_periods"],
                    session_type=sess_type,
                    is_locked=False,
                    is_provisional=bool(entry.get("is_provisional")),
                    custom_label=None if matched_subj else raw_abbr,
                )
            )

    mapping_list = sorted(detected_mappings.values(), key=lambda m: (m["match_status"] != "UNMAPPED", m["year_level"], m["raw_abbr"]))
    stats = {
        "total_blocks": len(snapshots),
        "p1_6_blocks": sum(1 for s in snapshots if s.start_period <= 6),
        "p7_blocks": sum(1 for s in snapshots if s.start_period == 7),
        "unmapped_count": sum(1 for m in mapping_list if m["match_status"] == "UNMAPPED"),
    }
    return snapshots, mapping_list, stats


def _imported_eval_config(db: Session, term_id: int) -> SolverConfig:
    solver_input = build_solver_input_from_db(db=db, term_id=term_id, base_version_id=None, locked_only=False)
    cfg = solver_input.config.model_copy()
    cfg.allow_partial_draft = True
    cfg.enforce_excess_hours_as_hard = False
    cfg.enforce_p7_outside_syllabus = False
    cfg.enforce_lab_only_practical = False
    cfg.enforce_max_2_practical_slots = False
    cfg.enforce_min_3_lecture_mornings = False
    return cfg


def preview_handmade_import(
    db: Session,
    term_id: int,
    content: bytes,
    filename: str = "imported.xlsx",
) -> dict:
    """Parse uploaded handmade Excel workbook and run non-destructive constraint audit preview."""
    parsed = parse_master_workbook_bytes(content, filename)
    snapshots, mapping_list, stats = _build_snapshots_from_parsed(db, term_id, parsed)

    cfg = _imported_eval_config(db, term_id)
    solver_input = build_solver_input_from_db(db=db, term_id=term_id, base_version_id=None, locked_only=False, config=cfg)
    unsched = compute_unscheduled_items(solver_input, snapshots)
    cross_check = validate_schedule(solver_input, snapshots, unsched)

    preview_id = f"imp_prev_{uuid.uuid4().hex[:12]}"
    if len(_PREVIEW_CACHE) > 20:
        _PREVIEW_CACHE.clear()
    _PREVIEW_CACHE[preview_id] = {"term_id": term_id, "parsed": parsed}

    return {
        "preview_id": preview_id,
        "filename": filename,
        "sheets": parsed["sheets"],
        "stats": stats,
        "mappings": mapping_list,
        "preview_sessions": [s.model_dump() for s in snapshots],
        "validation": cross_check.model_dump(),
        "preserved_arrangement": True,
    }


def _ensure_be_rotating_batches(db: Session, term_id: int, div_be: Division) -> dict[str, PracticalGroup]:
    """Ensure fixed B1, B2, B3 batches exist for BE without modifying v1's provisional G1 groups."""
    existing = {
        g.name.upper(): g
        for g in db.query(PracticalGroup).filter(PracticalGroup.term_id == term_id, PracticalGroup.division_id == div_be.id).all()
    }
    res = dict(existing)
    for bname in ("B1", "B2", "B3"):
        if bname not in res:
            grp = PracticalGroup(
                term_id=term_id,
                division_id=div_be.id,
                name=bname,
                group_type="FIXED_BATCH",
                subject_id=None,
                is_provisional=False,
                active=True,
                notes="BE practical batch extracted from handmade timetable (v1_org / handmade import)",
            )
            db.add(grp)
            db.flush()
            res[bname] = grp
    return res


def commit_handmade_import(
    db: Session,
    term_id: int,
    payload: HandmadeImportCommitRequest,
    *,
    content: bytes | None = None,
    filename: str = "imported.xlsx",
    actor_username: str = "coordinator",
    actor_role: str = "COORDINATOR",
    status_override: str | None = None,
    version_number_override: int | None = None,
) -> tuple[ScheduleVersion, dict]:
    """Commit parsed handmade Excel workbook as a faithful, un-rearranged ScheduleVersion."""
    if content is not None:
        parsed = parse_master_workbook_bytes(content, filename)
    elif payload.preview_id and payload.preview_id in _PREVIEW_CACHE:
        parsed = _PREVIEW_CACHE[payload.preview_id]["parsed"]
    else:
        raise HTTPException(status_code=400, detail="Preview expired or file content missing; please re-upload preview.")

    div_be = db.query(Division).filter(Division.term_id == term_id, Division.name == "BE").first()
    if div_be and payload.create_be_rotating_batches:
        _ensure_be_rotating_batches(db, term_id, div_be)

    # Apply CREATE_NEW subject actions cleanly into catalog before resolving snapshots
    mapping_map: dict[str, HandmadeImportMappingItem] = {m.raw_abbr.upper(): m for m in payload.mappings}
    existing_subjs = db.query(Subject).filter(Subject.term_id == term_id).all()
    subj_by_code = {s.code.upper(): s for s in existing_subjs}
    for m in payload.mappings:
        if m.action == "CREATE_NEW":
            code = (m.new_subject_code or re.sub(r"[^A-Z0-9]+", "-", m.raw_abbr.upper()).strip("-") or "CUSTOM")[:36]
            if code.upper() in subj_by_code:
                existing_s = subj_by_code[code.upper()]
            else:
                existing_s = Subject(
                    term_id=term_id,
                    code=code,
                    name=m.new_subject_name or m.raw_abbr,
                    short_name=(m.new_short_name or m.raw_abbr)[:36],
                    year_level=m.new_year_level or "SE",
                    category="TRAINING" if m.new_subject_kind == "TRAINING" else "ACTIVITY",
                    subject_kind=m.new_subject_kind or "TRAINING",
                    is_compulsory=False,
                    notes=f"Created during handmade import from '{parsed['filename']}'",
                )
                db.add(existing_s)
                db.flush()
                subj_by_code[code.upper()] = existing_s
            mapping_map[m.raw_abbr.upper()] = HandmadeImportMappingItem(
                raw_abbr=m.raw_abbr,
                action="MAP",
                subject_id=existing_s.id,
            )

    snapshots, _, stats = _build_snapshots_from_parsed(db, term_id, parsed, mapping_map)

    cfg = _imported_eval_config(db, term_id)
    solver_input = build_solver_input_from_db(db=db, term_id=term_id, base_version_id=None, locked_only=False, config=cfg)
    unsched = compute_unscheduled_items(solver_input, snapshots)
    cross_check = validate_schedule(solver_input, snapshots, unsched)

    if payload.publish:
        db.query(ScheduleVersion).filter(ScheduleVersion.term_id == term_id, ScheduleVersion.status == "PUBLISHED").update({"status": "ARCHIVED"})

    max_v = db.query(ScheduleVersion.version_number).filter(ScheduleVersion.term_id == term_id).order_by(ScheduleVersion.version_number.desc()).first()
    ver_num = version_number_override if version_number_override is not None else ((max_v[0] + 1) if max_v else 1)
    total_sched = sum(s.duration_periods for s in snapshots if s.start_period <= 6)

    version = ScheduleVersion(
        term_id=term_id,
        version_number=ver_num,
        name=payload.version_name,
        status=status_override or ("PUBLISHED" if payload.publish else "DRAFT"),
        version_type="IMPORTED",
        is_approved=bool(payload.publish),
        solver_status="IMPORTED_EXACT",
        objective_score=0.0,
        solve_time_ms=0,
        total_required_hours=total_sched,
        total_scheduled_hours=total_sched,
        total_unscheduled_hours=sum(u.remaining_hours for u in unsched),
        hard_conflicts_count=len(cross_check.hard_conflicts),
        validation_summary_json=json.dumps(
            {
                "cross_check": cross_check.model_dump(),
                "import_source": parsed["filename"],
                "stats": stats,
            }
        ),
        created_by=actor_username,
        created_at=datetime.now(timezone.utc),
    )
    db.add(version)
    db.flush()

    for s in snapshots:
        db.add(
            ScheduledSession(
                version_id=version.id,
                requirement_id=s.requirement_id,
                faculty_id=s.faculty_id,
                secondary_faculty_id=s.secondary_faculty_id,
                display_faculty_code=s.display_faculty_code,
                subject_id=s.subject_id,
                division_id=s.division_id,
                practical_group_id=s.practical_group_id,
                room_id=s.room_id,
                day_of_week=s.day_of_week,
                start_period=s.start_period,
                duration_periods=s.duration_periods,
                session_type=s.session_type,
                is_locked=s.is_locked,
                is_provisional=s.is_provisional,
                attribution_status=s.attribution_status,
                sync_group_id=s.sync_group_id,
                split_group_id=s.split_group_id,
                split_part_index=s.split_part_index,
                custom_label=s.custom_label,
                notes=f"Preserved import from {parsed['filename']}",
            )
        )

    db.add(
        AuditLog(
            term_id=term_id,
            actor_username=actor_username,
            actor_role=actor_role,
            action="IMPORT_HANDMADE_TIMETABLE",
            entity_type="ScheduleVersion",
            entity_id=str(version.id),
            details_json=json.dumps({"filename": parsed["filename"], "name": payload.version_name, "blocks": len(snapshots)}),
        )
    )
    db.commit()
    db.refresh(version)
    return version, cross_check.model_dump()
