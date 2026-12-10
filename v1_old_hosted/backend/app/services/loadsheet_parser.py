"""Dynamic Excel faculty load-sheet parser and validator."""
from __future__ import annotations

import io
import re
from typing import Any

import openpyxl


HEADER_ALIASES = {
    "sr": ["sr", "sr.", "sr no", "sr. no", "s.no", "sno"],
    "faculty": ["name of faculty", "faculty", "faculty name", "teacher", "staff"],
    "code": ["code", "init", "initial", "abbr", "short"],
    "division": ["class", "div", "division", "year", "batch", "class/batch"],
    "subject": ["subject", "course", "subject name", "course name"],
    "th": ["th", "theory", "lect", "lecture", "l"],
    "pr": ["pr", "practical", "lab", "p", "tut"],
    "total": ["total", "tot", "load"],
    "proj_sem": ["project", "proj", "seminar", "proj/sem", "project/seminar"],
}


def _norm(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val).strip())


def _match_header(text: str) -> str | None:
    low = text.lower().strip()
    if not low:
        return None
    for canonical, aliases in HEADER_ALIASES.items():
        if low == canonical or any(a == low or a in low for a in aliases):
            return canonical
    return None


def _to_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return 0


def parse_loadsheet_excel(file_bytes: bytes, filename: str) -> dict:
    """Parse an uploaded Excel faculty workload sheet into structured preview rows and flags."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active

    header_row_idx: int | None = None
    col_map: dict[str, int] = {}

    for r in range(1, min(ws.max_row + 1, 20)):
        row_matches: dict[str, int] = {}
        for c in range(1, ws.max_column + 1):
            key = _match_header(_norm(ws.cell(r, c).value))
            if key and key not in row_matches:
                row_matches[key] = c
        if {"faculty", "subject"} <= set(row_matches.keys()) or (
            "subject" in row_matches and ("th" in row_matches or "pr" in row_matches)
        ):
            header_row_idx = r
            col_map = row_matches
            break

    if header_row_idx is None:
        return {
            "filename": filename,
            "sheet_name": ws.title,
            "detected_columns": {},
            "rows": [],
            "warnings": ["Could not detect standard workload table columns (Faculty, Class, Subject, TH, PR)."],
            "valid": False,
        }

    parsed_rows: list[dict] = []
    warnings: list[str] = []
    last_sr = 0
    last_faculty = ""
    last_code = ""

    for r in range(header_row_idx + 1, ws.max_row + 1):
        subj = _norm(ws.cell(r, col_map["subject"]).value) if "subject" in col_map else ""
        fac = _norm(ws.cell(r, col_map["faculty"]).value) if "faculty" in col_map else ""
        div = _norm(ws.cell(r, col_map["division"]).value) if "division" in col_map else ""
        sr_raw = _norm(ws.cell(r, col_map["sr"]).value) if "sr" in col_map else ""
        code = _norm(ws.cell(r, col_map["code"]).value) if "code" in col_map else ""

        if not any([subj, fac, div]):
            continue
        if subj.lower().startswith("total") or fac.lower().startswith("total"):
            continue

        if sr_raw:
            last_sr = _to_int(sr_raw)
        if fac:
            last_faculty = fac
        if code:
            last_code = code

        th = _to_int(ws.cell(r, col_map["th"]).value) if "th" in col_map else 0
        pr = _to_int(ws.cell(r, col_map["pr"]).value) if "pr" in col_map else 0
        tot = _to_int(ws.cell(r, col_map["total"]).value) if "total" in col_map else (th + pr)
        psem = _to_int(ws.cell(r, col_map["proj_sem"]).value) if "proj_sem" in col_map else 0

        row_flags: list[str] = []
        div_upper = div.upper()
        if "&" in div_upper and "SE" in div_upper:
            row_flags.append("SHARED_SE_SPLIT_REQUIRED")
        if "BE" in div_upper:
            row_flags.append("COMBINED_BE_DIVISION")
        if "COMP" in div_upper:
            row_flags.append("EXTERNAL_DEPARTMENT_CHECK")
        if not subj:
            row_flags.append("MISSING_SUBJECT")

        if row_flags:
            warnings.append(f"Row {r} ({last_faculty} - {div} {subj}): {', '.join(row_flags)}")

        parsed_rows.append(
            {
                "source_row": r,
                "sr_no": last_sr or len(parsed_rows) + 1,
                "faculty_name": last_faculty,
                "faculty_code": last_code or "".join(w[0] for w in last_faculty.split()[:3]).upper(),
                "division_text": div,
                "subject_name": subj,
                "th_hours": th,
                "pr_hours": pr,
                "total_hours": tot,
                "proj_sem_hours": psem,
                "flags": row_flags,
            }
        )

    return {
        "filename": filename,
        "sheet_name": ws.title,
        "detected_columns": col_map,
        "row_count": len(parsed_rows),
        "rows": parsed_rows,
        "warnings": warnings,
        "valid": len(parsed_rows) > 0,
    }
