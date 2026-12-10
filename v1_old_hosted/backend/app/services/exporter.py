"""Official reference-styled Day-Row x Time-Column Excel & PDF exporters matching reference timetable format."""
from __future__ import annotations

import io
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models.academic import AcademicTerm, Faculty, Subject
from app.models.system import SystemSetting
from app.services.p7_service import ensure_schedule_config
from app.services.timetable_views import build_version_projections

FONT_FAMILY = "Times New Roman"
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
BLACK_THIN = Side(style="thin", color="000000")
GRID_BORDER = Border(left=BLACK_THIN, right=BLACK_THIN, top=BLACK_THIN, bottom=BLACK_THIN)

PROHIBITED_REPORT_SHEETS = {"Validation Report", "Unscheduled & Metrics", "Subject Hours Report"}
TRINITY_LOGO_PATH = Path(__file__).resolve().parents[3] / "reference-data" / "trinity-logo_.png"


@dataclass
class ExcelExportOptions:
    include_subject_legend: bool = True
    include_faculty_legend: bool = True
    include_faculty_summary: bool = True
    include_tt_incharge_sig: bool = False
    include_hod_sig: bool = False
    include_dean_sig: bool = False


def resolve_export_options(
    db: Session,
    *,
    include_subject_legend: bool | None = None,
    include_faculty_legend: bool | None = None,
    include_faculty_summary: bool | None = None,
    include_tt_incharge_sig: bool | None = None,
    include_hod_sig: bool | None = None,
    include_dean_sig: bool | None = None,
) -> ExcelExportOptions:
    """Resolve optional footer toggles using persisted preferences overridden by explicit request params."""
    opts = ExcelExportOptions()
    pref_row = db.query(SystemSetting).filter(SystemSetting.key == "export_section_preferences").first()
    if pref_row and pref_row.value_json:
        try:
            parsed = json.loads(pref_row.value_json)
            if isinstance(parsed, dict):
                for field_name in (
                    "include_subject_legend",
                    "include_faculty_legend",
                    "include_faculty_summary",
                    "include_tt_incharge_sig",
                    "include_hod_sig",
                    "include_dean_sig",
                ):
                    if field_name in parsed:
                        setattr(opts, field_name, bool(parsed[field_name]))
        except (ValueError, TypeError):
            pass

    if include_subject_legend is not None:
        opts.include_subject_legend = bool(include_subject_legend)
    if include_faculty_legend is not None:
        opts.include_faculty_legend = bool(include_faculty_legend)
    if include_faculty_summary is not None:
        opts.include_faculty_summary = bool(include_faculty_summary)
    if include_tt_incharge_sig is not None:
        opts.include_tt_incharge_sig = bool(include_tt_incharge_sig)
    if include_hod_sig is not None:
        opts.include_hod_sig = bool(include_hod_sig)
    if include_dean_sig is not None:
        opts.include_dean_sig = bool(include_dean_sig)
    return opts


def _fmt_12h(hhmm: str) -> str:
    """Convert 24h 'HH:MM' strings into reference '8.45 AM' / '1.45 PM' format."""
    try:
        parts = hhmm.strip().split(":")
        h = int(parts[0])
        m = int(parts[1])
        suffix = "AM" if h < 12 else "PM"
        h12 = h if 1 <= h <= 12 else (h - 12 if h > 12 else 12)
        return f"{h12}.{m:02d} {suffix}"
    except Exception:
        return hhmm


def _fmt_range_multiline(start_t: str, end_t: str) -> str:
    return f"{_fmt_12h(start_t)}\n{_fmt_12h(end_t)}"


def _safe_sheet_title(raw: str) -> str:
    invalid = set('[]:*?/\\')
    cleaned = "".join("_" if ch in invalid else ch for ch in raw).strip()
    return (cleaned or "Sheet")[:31]


def _get_export_metadata(db: Session, term_id: int, version_meta: dict) -> dict:
    term = db.query(AcademicTerm).filter(AcademicTerm.id == term_id).first()
    sig_row = db.query(SystemSetting).filter(SystemSetting.key == "export_signatories").first()
    sigs = {"tt_incharge": "", "hod": "", "dean_academics": "", "wef_date": ""}
    if sig_row and sig_row.value_json:
        try:
            sigs.update(json.loads(sig_row.value_json))
        except (ValueError, TypeError):
            pass

    wef = (sigs.get("wef_date") or "").strip()
    if not wef and version_meta.get("created_at"):
        try:
            dt = datetime.fromisoformat(str(version_meta["created_at"]).replace("Z", "+00:00"))
            wef = dt.strftime("%d/%m/%y")
        except ValueError:
            wef = ""

    sem_label = "Sem - II" if not term or term.semester_type.upper() == "EVEN" else "Sem - I"
    ay = term.academic_year if term else "2026-27"
    return {
        "department": "Department of Electronics & Telecommunication",
        "semester_line": f"{sem_label} (Academic Year {ay})",
        "college": "KJEI's TRINITY ACADEMY OF ENGINEERING, PUNE",
        "rev": f"Rev {int(version_meta.get('version_number', 1)):02d}",
        "wef": f"WEF {wef}" if wef else "",
        "tt_incharge": (sigs.get("tt_incharge") or "").strip(),
        "hod": (sigs.get("hod") or "").strip(),
        "dean_academics": (sigs.get("dean_academics") or "").strip(),
    }


def _format_cell_text(sessions: list[dict], view: str = "DIV") -> str:
    """Format cell text using clean official college timetable notation."""
    lines = []
    for s in sorted(sessions, key=lambda x: (x.get("practical_group_name") or "", x.get("division_name") or "")):
        prov = " [PROV]" if s.get("is_provisional") else ""
        subj = s.get("subject_short_name") or s.get("custom_label") or ""
        fac = s.get("display_faculty_code") or ""
        rm = s.get("room_code") or ""
        div_short = (s.get("division_name") or "").replace("-", " ")
        grp = s.get("practical_group_name")

        if view == "LAB":
            if grp:
                lines.append(f"{grp}: {subj}_{fac}{prov}" if fac and fac != "NONE" else f"{grp}: {subj}{prov}")
            else:
                lines.append(f"{div_short}: {subj} ({fac}){prov}" if fac and fac != "NONE" else f"{div_short}: {subj}{prov}")
        elif view == "FACULTY":
            if grp:
                lines.append(f"{div_short} [{grp}]: {subj}-{rm}{prov}")
            else:
                lines.append(f"{subj} ({div_short})-{rm}{prov}" if rm else f"{subj} ({div_short}){prov}")
        else:
            if grp:
                lines.append(
                    f"{grp}: {subj}_{fac}-{rm}{prov}"
                    if fac and fac != "NONE"
                    else f"{grp}: {subj}-{rm}{prov}"
                )
            else:
                fac_part = f"({fac})" if fac and fac != "NONE" else ""
                lines.append(f"{subj}{fac_part}-{rm}{prov}" if rm else f"{subj}{fac_part}{prov}")
    return "\n".join(lines)


def _apply_print_setup(ws, max_col: int, last_row: int, multi_page: bool = False) -> None:
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0 if multi_page else 1
    ws.page_margins.left = 0.35
    ws.page_margins.right = 0.35
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4
    ws.print_area = f"A1:{get_column_letter(max_col)}{last_row}"
    if multi_page:
        ws.print_title_rows = "1:6"


def _embed_trinity_logo(ws) -> None:
    """Embed KJEI Trinity logo into the official Excel header left margin cleanly without overlapping text."""
    if not TRINITY_LOGO_PATH.exists():
        return
    try:
        with PILImage.open(TRINITY_LOGO_PATH) as im:
            im_rgba = im.convert("RGBA")
            w, h = im_rgba.size
            target_h = 46
            target_w = max(24, int(round((w / max(1, h)) * target_h)))
            resized = im_rgba.resize((target_w, target_h), PILImage.Resampling.LANCZOS)
            buf = io.BytesIO()
            resized.save(buf, format="PNG")
            buf.seek(0)
            xl_img = XLImage(buf)
            xl_img.width = target_w
            xl_img.height = target_h
            ws.add_image(xl_img, "A1")
    except Exception:
        # Never block export generation if optional logo decoration fails
        return


def _write_official_header(ws, meta: dict, sheet_heading: str, max_col: int) -> None:
    right_start = max(5, max_col - 1)
    left_end = right_start - 1
    for r_i in range(1, 4):
        ws.row_dimensions[r_i].height = 17
        for c_i in range(1, max_col + 1):
            ws.cell(r_i, c_i).fill = WHITE_FILL
        ws.merge_cells(start_row=r_i, start_column=1, end_row=r_i, end_column=left_end)
        ws.merge_cells(start_row=r_i, start_column=right_start, end_row=r_i, end_column=max_col)

    entries = [
        (1, 1, meta["department"], True, 11, "center"),
        (2, 1, meta["semester_line"], True, 10, "center"),
        (3, 1, meta["college"], True, 11, "center"),
        (1, right_start, meta["rev"], True, 10, "right"),
        (2, right_start, sheet_heading.upper(), True, 10, "right"),
        (3, right_start, meta["wef"], True, 10, "right"),
    ]
    for r_i, c_i, val, bold, size, horiz in entries:
        cell = ws.cell(r_i, c_i, val)
        cell.font = Font(name=FONT_FAMILY, size=size, bold=bold, color="000000")
        cell.alignment = Alignment(horizontal=horiz, vertical="center")
        cell.fill = WHITE_FILL
    _embed_trinity_logo(ws)


def _write_legends_and_signatures(
    ws,
    last_grid_row: int,
    max_col: int,
    used_subjects: list[tuple[str, str]],
    used_faculty: list[tuple[str, str]],
    meta: dict,
    extra_summary_rows: list[tuple[str, str]] | None = None,
    options: ExcelExportOptions | None = None,
) -> int:
    opts = options or ExcelExportOptions()
    cur_r = last_grid_row

    show_subj = bool(opts.include_subject_legend and used_subjects)
    show_fac = bool(opts.include_faculty_legend and used_faculty)

    if show_subj or show_fac:
        r = cur_r + 2
        if show_subj and show_fac:
            if max_col >= 10:
                left_end = 4
                right_start = 7
            else:
                mid_col = max(3, max_col // 2)
                left_end = mid_col
                right_start = mid_col + 1
        elif show_subj:
            left_end = min(6, max_col) if max_col >= 6 else max_col
            right_start = max_col + 1
        else:
            left_end = 0
            right_start = 1

        if show_subj:
            for c in range(1, left_end + 1):
                ws.cell(r, c).border = GRID_BORDER
                ws.cell(r, c).fill = WHITE_FILL
                ws.cell(r, c).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(r, 1, "Subject").font = Font(name=FONT_FAMILY, size=10, bold=True)
            ws.cell(r, 2, "Name of Subject").font = Font(name=FONT_FAMILY, size=10, bold=True)
            if left_end > 2:
                ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=left_end)

        if show_fac:
            fac_end = max_col if show_subj else min(6, max_col)
            for c in range(right_start, fac_end + 1):
                ws.cell(r, c).border = GRID_BORDER
                ws.cell(r, c).fill = WHITE_FILL
                ws.cell(r, c).alignment = Alignment(horizontal="center" if c == right_start else "left", vertical="center")
            ws.cell(r, right_start, "Initials").font = Font(name=FONT_FAMILY, size=10, bold=True)
            ws.cell(r, right_start + 1, "Name of faculty").font = Font(name=FONT_FAMILY, size=10, bold=True)
            if fac_end > right_start + 1:
                ws.merge_cells(start_row=r, start_column=right_start + 1, end_row=r, end_column=fac_end)

        ws.row_dimensions[r].height = 20
        n_subj = len(used_subjects) if show_subj else 0
        n_fac = len(used_faculty) if show_fac else 0
        max_leg = max(n_subj, n_fac)
        fac_end = max_col if show_subj else min(6, max_col)

        for idx in range(max_leg):
            rr = r + 1 + idx
            ws.row_dimensions[rr].height = 18
            if show_subj and idx < n_subj:
                scode, sname = used_subjects[idx]
                for c in range(1, left_end + 1):
                    ws.cell(rr, c).border = GRID_BORDER
                    ws.cell(rr, c).fill = WHITE_FILL
                    ws.cell(rr, c).alignment = Alignment(
                        horizontal="left" if c >= 2 else "center", vertical="center", wrap_text=True
                    )
                ws.cell(rr, 1, scode).font = Font(name=FONT_FAMILY, size=10, bold=True)
                ws.cell(rr, 2, sname).font = Font(name=FONT_FAMILY, size=10, bold=True)
                if left_end > 2:
                    ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=left_end)

            if show_fac and idx < n_fac:
                fcode, fname = used_faculty[idx]
                for c in range(right_start, fac_end + 1):
                    ws.cell(rr, c).border = GRID_BORDER
                    ws.cell(rr, c).fill = WHITE_FILL
                    ws.cell(rr, c).alignment = Alignment(
                        horizontal="left" if c >= right_start + 1 else "center", vertical="center", wrap_text=True
                    )
                ws.cell(rr, right_start, fcode).font = Font(name=FONT_FAMILY, size=10, bold=True)
                ws.cell(rr, right_start + 1, fname).font = Font(name=FONT_FAMILY, size=10, bold=True)
                if fac_end > right_start + 1:
                    ws.merge_cells(start_row=rr, start_column=right_start + 1, end_row=rr, end_column=fac_end)

        cur_r = r + max_leg

    if opts.include_faculty_summary and extra_summary_rows:
        cur_r += 2
        key_end = 3 if max_col >= 8 else 2
        for k, v in extra_summary_rows:
            if key_end > 1:
                ws.merge_cells(start_row=cur_r, start_column=1, end_row=cur_r, end_column=key_end)
            if max_col > key_end + 1:
                ws.merge_cells(start_row=cur_r, start_column=key_end + 1, end_row=cur_r, end_column=max_col)
            ck = ws.cell(cur_r, 1, k)
            ck.font = Font(name=FONT_FAMILY, size=10, bold=True)
            ck.alignment = Alignment(horizontal="left", vertical="center")
            cv = ws.cell(cur_r, key_end + 1, v)
            cv.font = Font(name=FONT_FAMILY, size=10)
            cv.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            for c in range(1, max_col + 1):
                ws.cell(cur_r, c).border = GRID_BORDER
                ws.cell(cur_r, c).fill = WHITE_FILL
            ws.row_dimensions[cur_r].height = max(19, 14 * (1 + len(v) // 85))
            cur_r += 1
        cur_r -= 1

    active_sigs: list[tuple[str, str]] = []
    if opts.include_tt_incharge_sig:
        active_sigs.append((meta["tt_incharge"], "Time Table In Charge"))
    if opts.include_hod_sig:
        active_sigs.append((meta["hod"], "HOD (E&TC)"))
    if opts.include_dean_sig:
        active_sigs.append((meta["dean_academics"], "Dean Academics"))

    if not active_sigs:
        return cur_r

    sig_row = cur_r + 3
    ws.row_dimensions[sig_row].height = 24
    ws.row_dimensions[sig_row + 1].height = 18

    if len(active_sigs) == 3 and max_col >= 11:
        sig_spans = [(1, 3), (5, 7), (9, 11)]
    elif len(active_sigs) == 3:
        third = max(2, max_col // 3)
        sig_spans = [(1, min(third, max_col)), (third + 1, min(2 * third, max_col)), (2 * third + 1, max_col)]
    elif len(active_sigs) == 2:
        half = max(2, max_col // 2)
        sig_spans = [(1, half), (half + 1, max_col)]
    else:
        sig_spans = [(1, max_col)]

    for (c1, c2), (name_txt, title_txt) in zip(sig_spans, active_sigs):
        if c1 > max_col:
            continue
        c2 = max(c1, min(c2, max_col))
        if c2 > c1:
            ws.merge_cells(start_row=sig_row, start_column=c1, end_row=sig_row, end_column=c2)
            ws.merge_cells(start_row=sig_row + 1, start_column=c1, end_row=sig_row + 1, end_column=c2)
        c_top = ws.cell(sig_row, c1, name_txt if name_txt else "")
        c_top.font = Font(name=FONT_FAMILY, size=10, bold=bool(name_txt))
        c_top.alignment = Alignment(horizontal="center", vertical="bottom")
        c_top.fill = WHITE_FILL
        c_bot = ws.cell(sig_row + 1, c1, title_txt)
        c_bot.font = Font(name=FONT_FAMILY, size=10, bold=True)
        c_bot.alignment = Alignment(horizontal="center", vertical="top")
        c_bot.fill = WHITE_FILL
    return sig_row + 1


def _build_column_layout(periods: list[dict], breaks: list[dict], p7_config: dict) -> list[dict]:
    """Build chronological columns [P1, P2, BREAK, P3, P4, BREAK, P5, P6, P7] matching reference."""
    period_map = {int(p["period_no"]): p for p in periods}
    breaks_after: dict[int, list[dict]] = defaultdict(list)
    for brk in sorted(breaks, key=lambda b: int(b.get("after_period", 0))):
        breaks_after[int(brk.get("after_period", 0))].append(brk)

    p7_dur = int(p7_config.get("duration_minutes", 45) or 45)
    cols: list[dict] = []
    for p_no in range(1, 8):
        p_info = period_map.get(p_no, {})
        if p_no == 7:
            st = p7_config.get("start_time") or p_info.get("start_time") or "15:45"
            et = p7_config.get("end_time") or p_info.get("end_time") or "16:30"
            dur = p7_dur
        else:
            st = p_info.get("start_time", "")
            et = p_info.get("end_time", "")
            dur = int(p_info.get("duration_minutes", 60) or 60)
        cols.append(
            {
                "kind": "PERIOD",
                "period_no": p_no,
                "start_time": st,
                "end_time": et,
                "duration_minutes": dur,
                "header": _fmt_range_multiline(st, et) if (st and et) else f"P{p_no}",
            }
        )
        for brk in breaks_after.get(p_no, []):
            cols.append(
                {
                    "kind": "BREAK",
                    "after_period": p_no,
                    "label": "B\nR\nE\nA\nK",
                    "break_meta": brk,
                }
            )
    return cols


def _build_sheet_faculty_summary_rows(sessions: list[dict], fac_map: dict[str, str]) -> list[tuple[str, str]]:
    """Build compact per-faculty summary rows for Faculty Summary Block when enabled."""
    stats: dict[str, dict] = {}
    for s in sessions:
        raw_fc = (s.get("display_faculty_code") or "").strip()
        if not raw_fc:
            continue
        codes = [c.strip() for c in raw_fc.split("/") if c.strip()]
        for fc in codes:
            entry = stats.setdefault(fc, {"lec": 0, "pr": 0, "classes": set(), "subjects": set()})
            dur = int(s.get("duration_periods") or 1)
            if (s.get("session_type") or "").upper() == "PRACTICAL":
                entry["pr"] += dur
            else:
                entry["lec"] += dur
            if s.get("division_name"):
                entry["classes"].add(s["division_name"])
            if s.get("subject_short_name"):
                entry["subjects"].add(s["subject_short_name"])
    rows: list[tuple[str, str]] = []
    for fc in sorted(stats.keys()):
        st = stats[fc]
        fname = "External / Non-Department Faculty" if fc == "NONE" else fac_map.get(fc, fc)
        tot = st["lec"] + st["pr"]
        cls_txt = ", ".join(sorted(st["classes"])) or "-"
        subj_txt = ", ".join(sorted(st["subjects"])) or "-"
        rows.append((f"{fc} ({fname})", f"Lec: {st['lec']}h · PR: {st['pr']}h · Total: {tot}h | Classes: {cls_txt} | Subjects: {subj_txt}"))
    return rows


def _populate_reference_grid(
    ws,
    meta: dict,
    sheet_heading: str,
    context_col_header: str,
    day_rows: list[dict],
    periods: list[dict],
    breaks: list[dict],
    p7_config: dict,
    subj_name_by_short: dict[str, str],
    fac_name_by_code: dict[str, str],
    view: str = "DIV",
    show_free_marker: bool = False,
    extra_summary_rows: list[tuple[str, str]] | None = None,
    multi_page: bool = False,
    options: ExcelExportOptions | None = None,
) -> None:
    """
    Populate official institutional Day-Row x Period-Column timetable matching reference format:
      - Col 1 (A): Time / Day (split header rows 5 & 6; merged vertically per day in Master/Common Lab)
      - Col 2 (B): Class / Context
      - Cols 3..max_col: Chronological periods P1..P7 with vertical BREAK columns after P2 & P4.
      - Each vertical BREAK column merges from Row 5 down to the bottom data row with 'B\\nR\\nE\\nA\\nK'.
      - Continuous 2h practicals (P1-P2, P3-P4, P5-P6) merge horizontally within each day row.
      - Pure white background, thin black borders, Times New Roman serif typography.
    day_rows item: {"day_idx": int, "day_name": str, "context_label": str, "slots": {period_no: [session]}, "p7_text": str}
    """
    col_specs = _build_column_layout(periods, breaks, p7_config)
    max_col = 2 + len(col_specs)
    _write_official_header(ws, meta, sheet_heading, max_col=max_col)

    ws.row_dimensions[4].height = 6
    ws.column_dimensions["A"].width = 13.5
    ws.column_dimensions["B"].width = 12.5
    p7_dur = int(p7_config.get("duration_minutes", 45) or 45)
    p7_width = max(11.5, min(25.0, round(20.0 * (p7_dur / 60.0), 2)))

    period_to_col_idx: dict[int, int] = {}
    break_col_indices: list[int] = []
    for offset, spec in enumerate(col_specs):
        c_idx = 3 + offset
        col_let = get_column_letter(c_idx)
        if spec["kind"] == "BREAK":
            ws.column_dimensions[col_let].width = 4.2
            break_col_indices.append(c_idx)
        else:
            p_no = spec["period_no"]
            period_to_col_idx[p_no] = c_idx
            ws.column_dimensions[col_let].width = p7_width if p_no == 7 else 19.5

    # Header Rows 5 & 6 matching TE B reference: A5='Time', A6='Day', B5:B6='Class', Periods merged R5:R6
    ws.row_dimensions[5].height = 20
    ws.row_dimensions[6].height = 20

    c_time = ws.cell(5, 1, "Time")
    c_time.font = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
    c_time.alignment = Alignment(horizontal="center", vertical="center")
    c_time.fill = WHITE_FILL
    c_time.border = GRID_BORDER

    c_day = ws.cell(6, 1, "Day")
    c_day.font = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
    c_day.alignment = Alignment(horizontal="center", vertical="center")
    c_day.fill = WHITE_FILL
    c_day.border = GRID_BORDER

    for rr in (5, 6):
        ws.cell(rr, 2).fill = WHITE_FILL
        ws.cell(rr, 2).border = GRID_BORDER
    c_ctx = ws.cell(5, 2, context_col_header)
    c_ctx.font = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
    c_ctx.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=5, start_column=2, end_row=6, end_column=2)

    for offset, spec in enumerate(col_specs):
        c_idx = 3 + offset
        if spec["kind"] == "PERIOD":
            for rr in (5, 6):
                ws.cell(rr, c_idx).fill = WHITE_FILL
                ws.cell(rr, c_idx).border = GRID_BORDER
            cell = ws.cell(5, c_idx, spec["header"])
            cell.font = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.merge_cells(start_row=5, start_column=c_idx, end_row=6, end_column=c_idx)

    start_data_row = 7
    last_data_row = start_data_row + max(len(day_rows), 1) - 1

    # Merge each vertical BREAK column cleanly from Row 5 down through last_data_row
    for b_idx in break_col_indices:
        for rr in range(5, last_data_row + 1):
            ws.cell(rr, b_idx).fill = WHITE_FILL
            ws.cell(rr, b_idx).border = GRID_BORDER
        b_cell = ws.cell(5, b_idx, "B\nR\nE\nA\nK")
        b_cell.font = Font(name=FONT_FAMILY, size=9, bold=True, color="000000")
        b_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.merge_cells(start_row=5, start_column=b_idx, end_row=last_data_row, end_column=b_idx)

    seen_subjs: dict[str, str] = {}
    seen_facs: dict[str, str] = {}

    row_cursor = start_data_row
    day_spans: list[tuple[int, int, str]] = []
    cur_span_start = row_cursor
    cur_day_key: int | None = None

    for idx_r, dr in enumerate(day_rows):
        d_idx = dr["day_idx"]
        d_name = dr["day_name"]
        if cur_day_key is None:
            cur_day_key = d_idx
            cur_span_start = row_cursor
        elif cur_day_key != d_idx:
            day_spans.append((cur_span_start, row_cursor - 1, day_rows[idx_r - 1]["day_name"]))
            cur_day_key = d_idx
            cur_span_start = row_cursor

        c_d = ws.cell(row_cursor, 1, d_name)
        c_d.font = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
        c_d.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c_d.fill = WHITE_FILL
        c_d.border = GRID_BORDER

        c_c = ws.cell(row_cursor, 2, dr["context_label"])
        c_c.font = Font(name=FONT_FAMILY, size=9, bold=True, color="000000")
        c_c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c_c.fill = WHITE_FILL
        c_c.border = GRID_BORDER

        slots = dr["slots"]
        p7_text = dr.get("p7_text", "")
        max_lines = max(1, len(str(dr["context_label"]).splitlines()))

        for p_no in range(1, 8):
            c_idx = period_to_col_idx.get(p_no)
            if not c_idx:
                continue
            items = slots.get(p_no, [])
            if items:
                text = _format_cell_text(items, view=view)
                max_lines = max(max_lines, len(text.splitlines()))
                for it in items:
                    sh = it.get("subject_short_name") or it.get("custom_label") or ""
                    if sh:
                        seen_subjs[sh] = it.get("subject_name") or subj_name_by_short.get(sh, sh)
                    fc = it.get("display_faculty_code") or ""
                    if fc and "/" not in fc:
                        seen_facs[fc] = (
                            "External / Non-Department Faculty" if fc == "NONE" else fac_name_by_code.get(fc, fc)
                        )
                    elif fc and "/" in fc:
                        for part_fc in [pf.strip() for pf in fc.split("/")]:
                            seen_facs[part_fc] = (
                                "External / Non-Department Faculty"
                                if part_fc == "NONE"
                                else fac_name_by_code.get(part_fc, part_fc)
                            )
                cell = ws.cell(row_cursor, c_idx, text)
                cell.font = Font(name=FONT_FAMILY, size=9, bold=True, color="000000")
            elif p_no == 7:
                if p7_text:
                    max_lines = max(max_lines, len(str(p7_text).splitlines()))
                cell = ws.cell(row_cursor, c_idx, p7_text)
                cell.font = Font(name=FONT_FAMILY, size=9, bold=True, color="000000")
            else:
                blank_txt = "FREE" if show_free_marker else ""
                cell = ws.cell(row_cursor, c_idx, blank_txt)
                cell.font = Font(
                    name=FONT_FAMILY,
                    size=9,
                    bold=False,
                    italic=show_free_marker,
                    color="64748B" if show_free_marker else "000000",
                )
            cell.fill = WHITE_FILL
            cell.border = GRID_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        # Horizontal merge for continuous 2h practical blocks across P1-P2, P3-P4, P5-P6
        for sp in (1, 3, 5):
            c1 = period_to_col_idx.get(sp)
            c2 = period_to_col_idx.get(sp + 1)
            if not c1 or not c2 or c2 != c1 + 1:
                continue
            it1 = slots.get(sp, [])
            it2 = slots.get(sp + 1, [])
            if (
                it1
                and it2
                and all(it.get("duration_periods") == 2 and it.get("start_period") == sp for it in it1)
                and [it.get("id") for it in it1] == [it.get("id") for it in it2]
            ):
                ws.merge_cells(start_row=row_cursor, start_column=c1, end_row=row_cursor, end_column=c2)

        ws.row_dimensions[row_cursor].height = max(44.0, float(13 * max_lines + 10))
        row_cursor += 1

    if day_rows:
        day_spans.append((cur_span_start, row_cursor - 1, day_rows[-1]["day_name"]))

    for r_start, r_end, d_name in day_spans:
        if r_end > r_start:
            for rr in range(r_start, r_end + 1):
                ws.cell(rr, 1).border = GRID_BORDER
                ws.cell(rr, 1).fill = WHITE_FILL
            ws.cell(r_start, 1, d_name)
            ws.merge_cells(start_row=r_start, start_column=1, end_row=r_end, end_column=1)

    last_row = _write_legends_and_signatures(
        ws,
        last_data_row,
        max_col,
        sorted(seen_subjs.items()),
        sorted(seen_facs.items()),
        meta,
        extra_summary_rows=extra_summary_rows,
        options=options,
    )
    _apply_print_setup(ws, max_col, last_row, multi_page=multi_page)


def _lookup_maps(db: Session, term_id: int) -> tuple[dict[str, str], dict[str, str]]:
    subjs = db.query(Subject).filter(Subject.term_id == term_id).all()
    facs = db.query(Faculty).filter(Faculty.term_id == term_id).all()
    return (
        {s.short_name: s.name for s in subjs},
        {f.code: f.full_name for f in facs},
    )


def _finalize_bytes(wb: openpyxl.Workbook) -> bytes:
    for bad in PROHIBITED_REPORT_SHEETS:
        if bad in wb.sheetnames:
            del wb[bad]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_master_excel(
    db: Session,
    version_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Master Timetable workbook containing ALL divisions/sections ONLY (Day-Row x Time-Column + Vertical BREAKs)."""
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    proj = build_version_projections(db, version_id)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Master Timetable"

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    sessions = proj["sessions"]
    divs = proj["divisions"]
    p7_by_div_day = {(p["division_id"], p["day_of_week"]): p["title"] for p in proj["p7_activities"]}

    day_rows = []
    for d_idx, d_name in enumerate(days):
        for div in divs:
            slots: dict[int, list[dict]] = defaultdict(list)
            for s in sessions:
                if s["day_of_week"] == d_idx and s["division_id"] == div["id"]:
                    for off in range(s["duration_periods"]):
                        slots[s["start_period"] + off].append(s)
            day_rows.append(
                {
                    "day_idx": d_idx,
                    "day_name": d_name,
                    "context_label": f"{div['name']}\n{div['home_room_code'] or '-'}",
                    "slots": slots,
                    "p7_text": p7_by_div_day.get((div["id"], d_idx), ""),
                }
            )

    fac_summary = _build_sheet_faculty_summary_rows(sessions, fac_map) if opts.include_faculty_summary else None
    _populate_reference_grid(
        ws,
        meta,
        "MASTER TIME TABLE",
        "Class",
        day_rows,
        periods,
        breaks,
        p7_config,
        subj_map,
        fac_map,
        view="DIV",
        extra_summary_rows=fac_summary,
        multi_page=True,
        options=opts,
    )
    return _finalize_bytes(wb), "ENTC_Master_Timetable.xlsx"


def export_division_excel(
    db: Session,
    version_id: int,
    division_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Individual Class Timetable workbook matching reference TE B image layout."""
    from fastapi import HTTPException
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver_row:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    proj = build_version_projections(db, version_id)
    div = next((d for d in proj["divisions"] if d["id"] == division_id), None)
    if not div:
        raise HTTPException(status_code=404, detail="Division not found")

    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = _safe_sheet_title(div["name"])

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    sessions = [s for s in proj["sessions"] if s["division_id"] == division_id]
    p7_by_day = {p["day_of_week"]: p["title"] for p in proj["p7_activities"] if p["division_id"] == division_id}

    ctx_lbl = f"{div['name'].replace('-', ' ')}\n{div['home_room_code'] or '-'}"
    day_rows = []
    for d_idx, d_name in enumerate(days):
        slots: dict[int, list[dict]] = defaultdict(list)
        for s in sessions:
            if s["day_of_week"] == d_idx:
                for off in range(s["duration_periods"]):
                    slots[s["start_period"] + off].append(s)
        day_rows.append(
            {
                "day_idx": d_idx,
                "day_name": d_name,
                "context_label": ctx_lbl,
                "slots": slots,
                "p7_text": p7_by_day.get(d_idx, ""),
            }
        )

    div_heading = f"{div['name'].replace('-', ' ')} TIME TABLE"
    fac_summary = _build_sheet_faculty_summary_rows(sessions, fac_map) if opts.include_faculty_summary else None
    _populate_reference_grid(
        ws,
        meta,
        div_heading,
        "Class",
        day_rows,
        periods,
        breaks,
        p7_config,
        subj_map,
        fac_map,
        view="DIV",
        extra_summary_rows=fac_summary,
        multi_page=False,
        options=opts,
    )
    safe_code = div["name"].replace("-", "_").replace(" ", "_")
    return _finalize_bytes(wb), f"ENTC_{safe_code}_Timetable.xlsx"


def export_common_labs_excel(
    db: Session,
    version_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Common Laboratory Timetable workbook containing ALL labs and utilization."""
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    proj = build_version_projections(db, version_id)
    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Common Laboratory"

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    labs = proj["labs"]
    lab_ids = {lb["id"] for lb in labs}
    sessions = [s for s in proj["sessions"] if s["room_id"] in lab_ids]

    day_rows = []
    for d_idx, d_name in enumerate(days):
        for lb in labs:
            slots: dict[int, list[dict]] = defaultdict(list)
            for s in sessions:
                if s["day_of_week"] == d_idx and s["room_id"] == lb["id"]:
                    for off in range(s["duration_periods"]):
                        slots[s["start_period"] + off].append(s)
            day_rows.append(
                {
                    "day_idx": d_idx,
                    "day_name": d_name,
                    "context_label": f"Lab {lb['code']}",
                    "slots": slots,
                    "p7_text": "",
                }
            )

    lab_util = proj["occupancy"].get("lab_utilization") or {}
    util_rows: list[tuple[str, str]] = []
    if lab_util:
        util_rows.append(
            (
                "Overall Lab Utilization",
                f"{lab_util.get('occupied_hours', 0)} / {lab_util.get('total_available_hours', 0)} hrs "
                f"({lab_util.get('overall_utilization_pct', 0)}% · Target >= {lab_util.get('target_utilization_pct', 50)}%)",
            )
        )
        for lr in lab_util.get("labs", []):
            util_rows.append(
                (
                    f"Lab {lr['room_code']} Utilization",
                    f"{lr['occupied_hours']} / {lr['available_hours']} hrs ({lr['utilization_pct']}%, Unused: {lr['unused_hours']}h)",
                )
            )

    _populate_reference_grid(
        ws,
        meta,
        "COMMON LABORATORY TIME TABLE",
        "Lab",
        day_rows,
        periods,
        breaks,
        p7_config,
        subj_map,
        fac_map,
        view="LAB",
        extra_summary_rows=util_rows,
        multi_page=True,
        options=opts,
    )
    return _finalize_bytes(wb), "ENTC_Common_Laboratory_Timetable.xlsx"


def export_individual_lab_excel(
    db: Session,
    version_id: int,
    room_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Individual Laboratory Timetable workbook matching reference LAB Timetable format."""
    from fastapi import HTTPException
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver_row:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    proj = build_version_projections(db, version_id)
    lab = next((l for l in proj["labs"] if l["id"] == room_id), None)
    if not lab:
        raise HTTPException(status_code=404, detail="Laboratory room not found")

    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = _safe_sheet_title(f"Lab {lab['code']}")

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    sessions = [s for s in proj["sessions"] if s["room_id"] == room_id]

    day_rows = []
    for d_idx, d_name in enumerate(days):
        slots: dict[int, list[dict]] = defaultdict(list)
        for s in sessions:
            if s["day_of_week"] == d_idx:
                for off in range(s["duration_periods"]):
                    slots[s["start_period"] + off].append(s)
        day_rows.append(
            {
                "day_idx": d_idx,
                "day_name": d_name,
                "context_label": f"Lab {lab['code']}",
                "slots": slots,
                "p7_text": "",
            }
        )

    occ_hrs = sum(s["duration_periods"] for s in sessions if s["start_period"] <= 6)
    util_pct = round((occ_hrs / 30.0) * 100.0, 1)
    extra_rows = [
        ("Laboratory Room", f"{lab['name']} ({lab['code']})"),
        ("Lab Utilization", f"{occ_hrs} / 30 hrs ({util_pct}% weekly · Unused: {max(0, 30 - occ_hrs)} hrs)"),
    ]

    _populate_reference_grid(
        ws,
        meta,
        f"LAB {lab['code']} TIME TABLE",
        "Lab",
        day_rows,
        periods,
        breaks,
        p7_config,
        subj_map,
        fac_map,
        view="LAB",
        extra_summary_rows=extra_rows,
        multi_page=False,
        options=opts,
    )
    safe_lab = lab["code"].replace(" ", "_")
    return _finalize_bytes(wb), f"ENTC_Lab_{safe_lab}_Timetable.xlsx"


def _build_faculty_summary_rows(fac: dict, sessions: list[dict], days: list[str]) -> list[tuple[str, str]]:
    assigned_classes = sorted({s["division_name"] for s in sessions})
    assigned_labs = sorted({s["room_code"] for s in sessions if s["session_type"] == "PRACTICAL"})
    subjects = sorted({f"{s['subject_short_name']} ({s['subject_name']})" for s in sessions})
    lec_hrs = sum(s["duration_periods"] for s in sessions if s["session_type"] != "PRACTICAL")
    pr_hrs = sum(s["duration_periods"] for s in sessions if s["session_type"] == "PRACTICAL")

    busy_by_day: dict[int, set[int]] = defaultdict(set)
    for s in sessions:
        for off in range(s["duration_periods"]):
            busy_by_day[s["day_of_week"]].add(s["start_period"] + off)
    free_parts = []
    for d_idx, d_name in enumerate(days):
        frees = [f"P{p}" for p in range(1, 7) if p not in busy_by_day[d_idx]]
        free_parts.append(f"{d_name[:3]}: {', '.join(frees) if frees else 'None'}")

    return [
        ("Faculty Name", f"{fac['full_name']} ({fac['code']})"),
        ("Assigned Classes", ", ".join(assigned_classes) if assigned_classes else "None"),
        ("Subjects Taught", ", ".join(subjects) if subjects else "None"),
        ("Allocation Breakdown", f"Lectures/Tut: {lec_hrs}h · Practicals: {pr_hrs}h · Total Scheduled: {lec_hrs + pr_hrs}h"),
        ("Laboratories", ", ".join(assigned_labs) if assigned_labs else "Classroom Teaching Only"),
        ("Free Periods (P1–P6)", " | ".join(free_parts)),
    ]


def export_individual_faculty_excel(
    db: Session,
    version_id: int,
    faculty_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Individual Faculty Timetable workbook matching reference horizontal layout."""
    from fastapi import HTTPException
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver_row:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")
    proj = build_version_projections(db, version_id)
    fac = next((f for f in proj["faculty"] if f["id"] == faculty_id), None)
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")

    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = _safe_sheet_title(f"{fac['code']}")

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    f_sessions = [
        s for s in proj["sessions"] if s["faculty_id"] == faculty_id or s["secondary_faculty_id"] == faculty_id
    ]

    day_rows = []
    for d_idx, d_name in enumerate(days):
        slots: dict[int, list[dict]] = defaultdict(list)
        for s in f_sessions:
            if s["day_of_week"] == d_idx:
                for off in range(s["duration_periods"]):
                    slots[s["start_period"] + off].append(s)
        day_rows.append(
            {
                "day_idx": d_idx,
                "day_name": d_name,
                "context_label": fac["code"],
                "slots": slots,
                "p7_text": "",
            }
        )

    summary_rows = _build_faculty_summary_rows(fac, f_sessions, days)
    _populate_reference_grid(
        ws,
        meta,
        f"FACULTY: {fac['full_name']} ({fac['code']})",
        "Faculty",
        day_rows,
        periods,
        breaks,
        p7_config,
        subj_map,
        fac_map,
        view="FACULTY",
        show_free_marker=True,
        extra_summary_rows=summary_rows,
        multi_page=False,
        options=opts,
    )
    safe_code = fac["code"].replace(" ", "_")
    return _finalize_bytes(wb), f"ENTC_Faculty_{safe_code}_Timetable.xlsx"


def export_consolidated_faculty_excel(
    db: Session,
    version_id: int,
    options: ExcelExportOptions | None = None,
) -> tuple[bytes, str]:
    """Consolidated Faculty Timetable workbook (one tab per faculty member, reference layout)."""
    from app.models.schedule import ScheduleVersion

    opts = options or resolve_export_options(db)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    proj = build_version_projections(db, version_id)
    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]

    for fac in proj["faculty"]:
        ws = wb.create_sheet(_safe_sheet_title(fac["code"]))
        f_sessions = [
            s for s in proj["sessions"] if s["faculty_id"] == fac["id"] or s["secondary_faculty_id"] == fac["id"]
        ]
        day_rows = []
        for d_idx, d_name in enumerate(days):
            slots: dict[int, list[dict]] = defaultdict(list)
            for s in f_sessions:
                if s["day_of_week"] == d_idx:
                    for off in range(s["duration_periods"]):
                        slots[s["start_period"] + off].append(s)
            day_rows.append(
                {
                    "day_idx": d_idx,
                    "day_name": d_name,
                    "context_label": fac["code"],
                    "slots": slots,
                    "p7_text": "",
                }
            )

        _populate_reference_grid(
            ws,
            meta,
            f"FACULTY: {fac['full_name']} ({fac['code']})",
            "Faculty",
            day_rows,
            periods,
            breaks,
            p7_config,
            subj_map,
            fac_map,
            view="FACULTY",
            show_free_marker=True,
            extra_summary_rows=_build_faculty_summary_rows(fac, f_sessions, days),
            multi_page=False,
            options=opts,
        )

    return _finalize_bytes(wb), "ENTC_All_Faculty_Timetable.xlsx"


def build_export_preview(
    db: Session,
    version_id: int,
    *,
    category: str = "MASTER",
    target_id: int | None = None,
    options: ExcelExportOptions | None = None,
) -> dict:
    """Return structured official print-layout preview matching exact checked Optional Export Sections."""
    from fastapi import HTTPException
    from app.models.schedule import ScheduleVersion

    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not ver_row:
        raise HTTPException(status_code=404, detail="ScheduleVersion not found")

    opts = options or resolve_export_options(db)
    proj = build_version_projections(db, version_id)
    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    subj_map, fac_map = _lookup_maps(db, ver_row.term_id)
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)

    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    col_specs = _build_column_layout(periods, breaks, p7_config)
    days = proj["days"]
    all_sessions = proj["sessions"]

    cat_u = category.upper()
    if cat_u == "DIVISION" and target_id is not None:
        div = next((d for d in proj["divisions"] if d["id"] == target_id), None)
        if not div:
            raise HTTPException(status_code=404, detail="Division not found")
        sheet_heading = f"{div['name'].replace('-', ' ')} TIME TABLE"
        ctx_header = "Class"
        view_mode = "DIV"
        scoped_sessions = [s for s in all_sessions if s["division_id"] == target_id]
        p7_by_day = {p["day_of_week"]: p["title"] for p in proj["p7_activities"] if p["division_id"] == target_id}
        contexts = [(target_id, f"{div['name'].replace('-', ' ')}\n{div['home_room_code'] or '-'}")]
    elif cat_u == "LAB_COMMON":
        sheet_heading = "COMMON LABORATORY TIME TABLE"
        ctx_header = "Lab"
        view_mode = "LAB"
        lab_ids = {lb["id"] for lb in proj["labs"]}
        scoped_sessions = [s for s in all_sessions if s["room_id"] in lab_ids]
        contexts = [(lb["id"], f"Lab {lb['code']}") for lb in proj["labs"]]
        p7_by_day = {}
    elif cat_u == "LAB" and target_id is not None:
        lab = next((l for l in proj["labs"] if l["id"] == target_id), None)
        if not lab:
            raise HTTPException(status_code=404, detail="Laboratory room not found")
        sheet_heading = f"LAB {lab['code']} TIME TABLE"
        ctx_header = "Lab"
        view_mode = "LAB"
        scoped_sessions = [s for s in all_sessions if s["room_id"] == target_id]
        contexts = [(target_id, f"Lab {lab['code']}")]
        p7_by_day = {}
    elif cat_u == "FACULTY" and target_id is not None:
        fac = next((f for f in proj["faculty"] if f["id"] == target_id), None)
        if not fac:
            raise HTTPException(status_code=404, detail="Faculty not found")
        sheet_heading = f"FACULTY: {fac['full_name']} ({fac['code']})"
        ctx_header = "Faculty"
        view_mode = "FACULTY"
        scoped_sessions = [s for s in all_sessions if s["faculty_id"] == target_id or s["secondary_faculty_id"] == target_id]
        contexts = [(target_id, fac["code"])]
        p7_by_day = {}
    else:
        sheet_heading = "MASTER TIME TABLE"
        ctx_header = "Class"
        view_mode = "DIV"
        scoped_sessions = all_sessions
        contexts = [(d["id"], f"{d['name']}\n{d['home_room_code'] or '-'}") for d in proj["divisions"]]
        p7_by_day = {}

    p7_by_div_day = {(p["division_id"], p["day_of_week"]): p["title"] for p in proj["p7_activities"]}
    seen_subjs: dict[str, str] = {}
    seen_facs: dict[str, str] = {}
    rows_out: list[dict] = []

    for d_idx, d_name in enumerate(days):
        for ctx_id, ctx_lbl in contexts:
            slots: dict[int, list[dict]] = defaultdict(list)
            for s in scoped_sessions:
                if s["day_of_week"] != d_idx:
                    continue
                if cat_u in ("LAB_COMMON", "LAB"):
                    if s["room_id"] == ctx_id:
                        for off in range(s["duration_periods"]):
                            slots[s["start_period"] + off].append(s)
                elif cat_u == "FACULTY":
                    for off in range(s["duration_periods"]):
                        slots[s["start_period"] + off].append(s)
                else:
                    if s["division_id"] == ctx_id:
                        for off in range(s["duration_periods"]):
                            slots[s["start_period"] + off].append(s)
            p7_txt = p7_by_day.get(d_idx, "") if cat_u == "DIVISION" else (p7_by_div_day.get((ctx_id, d_idx), "") if cat_u == "MASTER" else "")
            cells = {}
            for p_no in range(1, 8):
                items = slots.get(p_no, [])
                if items:
                    cells[str(p_no)] = _format_cell_text(items, view=view_mode)
                    for it in items:
                        sh = it.get("subject_short_name") or it.get("custom_label") or ""
                        if sh:
                            seen_subjs[sh] = it.get("subject_name") or subj_map.get(sh, sh)
                        fc = it.get("display_faculty_code") or ""
                        for pf in [x.strip() for x in fc.split("/") if x.strip()]:
                            seen_facs[pf] = "External / Non-Department Faculty" if pf == "NONE" else fac_map.get(pf, pf)
                elif p_no == 7 and p7_txt:
                    cells[str(p_no)] = p7_txt
                else:
                    cells[str(p_no)] = "FREE" if view_mode == "FACULTY" and p_no <= 6 else ""
            rows_out.append({"day_name": d_name, "context_label": ctx_lbl, "cells": cells})

    summary_rows: list[tuple[str, str]] = []
    if opts.include_faculty_summary:
        if cat_u == "FACULTY" and target_id is not None:
            fac_obj = next(f for f in proj["faculty"] if f["id"] == target_id)
            summary_rows = _build_faculty_summary_rows(fac_obj, scoped_sessions, days)
        else:
            summary_rows = _build_sheet_faculty_summary_rows(scoped_sessions, fac_map)

    sigs_out = []
    if opts.include_tt_incharge_sig:
        sigs_out.append({"title": "Time Table In Charge", "name": meta["tt_incharge"]})
    if opts.include_hod_sig:
        sigs_out.append({"title": "HOD (E&TC)", "name": meta["hod"]})
    if opts.include_dean_sig:
        sigs_out.append({"title": "Dean Academics", "name": meta["dean_academics"]})

    return {
        "sheet_heading": sheet_heading,
        "context_col_header": ctx_header,
        "meta": meta,
        "columns": col_specs,
        "rows": rows_out,
        "options": {
            "include_subject_legend": opts.include_subject_legend,
            "include_faculty_legend": opts.include_faculty_legend,
            "include_faculty_summary": opts.include_faculty_summary,
            "include_tt_incharge_sig": opts.include_tt_incharge_sig,
            "include_hod_sig": opts.include_hod_sig,
            "include_dean_sig": opts.include_dean_sig,
        },
        "subject_legend": [{"code": k, "name": v} for k, v in sorted(seen_subjs.items())] if opts.include_subject_legend else [],
        "faculty_legend": [{"code": k, "name": v} for k, v in sorted(seen_facs.items())] if opts.include_faculty_legend else [],
        "faculty_summary": [{"label": k, "detail": v} for k, v in summary_rows] if opts.include_faculty_summary else [],
        "signatures": sigs_out,
    }


def export_timetable_excel(db: Session, version_id: int, options: ExcelExportOptions | None = None) -> bytes:
    """Default Excel export endpoint returns Master Timetable workbook cleanly."""
    data, _ = export_master_excel(db, version_id, options=options)
    return data


def export_timetable_pdf(db: Session, version_id: int) -> bytes:
    """Export landscape A4 PDF matching reference Day-Row x Period-Column layout + two vertical BREAK columns."""
    from app.models.schedule import ScheduleVersion

    proj = build_version_projections(db, version_id)
    ver_row = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).one()
    meta = _get_export_metadata(db, ver_row.term_id, proj["version"])
    sched_cfg = ensure_schedule_config(db, ver_row.term_id)
    periods = proj["periods"]
    breaks = proj.get("breaks") or sched_cfg["breaks"]
    p7_config = proj.get("p7_config") or sched_cfg["p7_config"]
    days = proj["days"]
    sessions = proj["sessions"]
    p7_by_div_day = {(p["division_id"], p["day_of_week"]): p["title"] for p in proj["p7_activities"]}
    col_specs = _build_column_layout(periods, breaks, p7_config)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=8 * mm,
        rightMargin=8 * mm,
        topMargin=8 * mm,
        bottomMargin=8 * mm,
    )
    styles = getSampleStyleSheet()
    story = []
    p7_dur = int(p7_config.get("duration_minutes", 45) or 45)
    p7_w_mm = max(21 * mm, min(36 * mm, 29 * mm * (p7_dur / 60.0)))

    col_widths = [21 * mm, 18 * mm]
    p_to_col: dict[int, int] = {}
    break_cols: list[int] = []
    header_row = ["Time / Day", "Class"]
    for idx_s, spec in enumerate(col_specs):
        c_i = 2 + idx_s
        if spec["kind"] == "BREAK":
            break_cols.append(c_i)
            col_widths.append(7 * mm)
            header_row.append("B\nR\nE\nA\nK")
        else:
            pno = spec["period_no"]
            p_to_col[pno] = c_i
            col_widths.append(p7_w_mm if pno == 7 else 29 * mm)
            header_row.append(spec["header"])

    for idx, div in enumerate(proj["divisions"]):
        if idx > 0:
            story.append(PageBreak())
        story.append(
            Paragraph(
                f"<b>{escape(meta['department'])} — {escape(meta['semester_line'])}</b><br/>"
                f"<b>{escape(meta['college'])}</b> | <b>{escape(div['name'])} TIME TABLE (Room {escape(div['home_room_code'] or '-')})</b>",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 3 * mm))

        rows_data = [header_row]
        style_cmds = [
            ("FONTNAME", (0, 0), (-1, -1), "Times-Roman"),
            ("FONTNAME", (0, 0), (-1, 0), "Times-Bold"),
            ("FONTNAME", (0, 0), (1, -1), "Times-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.0),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.75, colors.black),
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ]
        row_heights = [11 * mm]

        for d_idx, d_name in enumerate(days):
            r_idx = len(rows_data)
            row = [d_name, f"{div['name']}\n{div['home_room_code'] or '-'}"] + [""] * len(col_specs)
            slots: dict[int, list[dict]] = defaultdict(list)
            for s in sessions:
                if s["division_id"] == div["id"] and s["day_of_week"] == d_idx:
                    for off in range(s["duration_periods"]):
                        slots[s["start_period"] + off].append(s)

            max_lines = 2
            for p_no in range(1, 8):
                c_i = p_to_col.get(p_no)
                if c_i is None:
                    continue
                items = slots.get(p_no, [])
                if items:
                    txt = _format_cell_text(items, view="DIV")
                    max_lines = max(max_lines, len(txt.splitlines()))
                    row[c_i] = txt
                elif p_no == 7:
                    pt = p7_by_div_day.get((div["id"], d_idx), "")
                    row[c_i] = pt
                    max_lines = max(max_lines, len(pt.splitlines()))

            for sp in (1, 3, 5):
                c1, c2 = p_to_col.get(sp), p_to_col.get(sp + 1)
                if not c1 or not c2 or c2 != c1 + 1:
                    continue
                it1, it2 = slots.get(sp, []), slots.get(sp + 1, [])
                if (
                    it1
                    and it2
                    and all(it["duration_periods"] == 2 and it["start_period"] == sp for it in it1)
                    and [it["id"] for it in it1] == [it["id"] for it in it2]
                ):
                    style_cmds.append(("SPAN", (c1, r_idx), (c2, r_idx)))
                    row[c2] = ""

            rows_data.append(row)
            row_heights.append(max(14 * mm, (4.2 * mm) * max_lines + 4 * mm))

        last_r = len(rows_data) - 1
        for bc in break_cols:
            style_cmds.append(("SPAN", (bc, 0), (bc, last_r)))
            style_cmds.append(("FONTNAME", (bc, 0), (bc, last_r), "Times-Bold"))

        tbl = Table(rows_data, colWidths=col_widths, rowHeights=row_heights, repeatRows=1)
        tbl.setStyle(TableStyle(style_cmds))
        story.append(tbl)

    doc.build(story)
    return buf.getvalue()
