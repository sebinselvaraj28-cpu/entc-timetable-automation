"""Official reference-styled Black & White Times New Roman Excel exporter for V2."""
from __future__ import annotations

import io
import json
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.models.academic import (
    AcademicTerm,
    BatchGroup,
    Division,
    Faculty,
    Room,
    ScheduleSetting,
    Subject,
)
from app.models.schedule import ScheduledSession, ScheduleVersion
from app.services.seed_service import DEFAULT_SCHEDULE_CONFIG

FONT_FAMILY = "Times New Roman"
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
BLACK_THIN = Side(style="thin", color="000000")
GRID_BORDER = Border(left=BLACK_THIN, right=BLACK_THIN, top=BLACK_THIN, bottom=BLACK_THIN)

TRINITY_LOGO_CANDIDATES = [
    Path(__file__).resolve().parents[4] / "reference-data" / "trinity-logo_.png",
    Path(__file__).resolve().parents[4] / "frontend" / "public" / "trinity-logo.png",
]


@dataclass
class ExportFooterOptions:
    include_subject_legend: bool = True
    include_faculty_legend: bool = True
    include_signature_section: bool = False
    include_faculty_summary: bool = False


def sanitize_excel_value(value: str | int | float | None) -> str | int | float | None:
    """Neutralize spreadsheet formula injection payloads."""
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


def _safe_sheet_title(raw: str) -> str:
    invalid = set('[]:*?/\\')
    cleaned = "".join("_" if ch in invalid else ch for ch in raw).strip()
    return (cleaned or "Sheet")[:31]


def _fmt_12h(hhmm: str) -> str:
    try:
        parts = hhmm.strip().split(":")
        h = int(parts[0])
        m = int(parts[1])
        suffix = "AM" if h < 12 else "PM"
        h12 = h if 1 <= h <= 12 else (h - 12 if h > 12 else 12)
        return f"{h12}.{m:02d} {suffix}"
    except Exception:
        return hhmm


def _load_schedule_config(db: Session) -> dict:
    row = db.query(ScheduleSetting).filter(ScheduleSetting.key == "schedule_config").first()
    if row and row.value_json:
        try:
            return json.loads(row.value_json)
        except ValueError:
            pass
    return DEFAULT_SCHEDULE_CONFIG


def _build_columns(cfg: dict) -> list[dict]:
    """Build ordered column specs (Period or Break) matching the reference grid."""
    breaks_after = {int(b["after_period"]): b for b in cfg.get("breaks", [])}
    cols: list[dict] = []
    for p in cfg.get("periods", []):
        pno = int(p["period_no"])
        cols.append(
            {
                "kind": "period",
                "period_no": pno,
                "header": f"{_fmt_12h(p['start_time'])}\n{_fmt_12h(p['end_time'])}",
            }
        )
        if pno in breaks_after:
            cols.append({"kind": "break", "label": "B\nR\nE\nA\nK"})
    return cols


def _format_cell_lines(
    sessions: list[dict],
    view_kind: str,  # MASTER | CLASS | LAB | FACULTY
) -> str:
    lines: list[str] = []
    for s in sorted(sessions, key=lambda x: (x["division_name"], x["batch_name"] or "")):
        subj = s["custom_label"] or s["subject_short_name"]
        fac = s["faculty_code"]
        rm = s["room_code"]
        batch = s["batch_name"]
        div = s["division_name"]

        if view_kind == "MASTER":
            prefix = f"{div}:"
            if batch:
                lines.append(f"{prefix}{batch}:{subj}_{fac}-{rm}")
            else:
                lines.append(f"{prefix}{subj}({fac})-{rm}")
        elif view_kind == "CLASS":
            if batch:
                lines.append(f"{batch}:{subj}_{fac}-{rm}")
            else:
                lines.append(f"{subj}({fac})-{rm}")
        elif view_kind == "LAB":
            btag = f"({batch})" if batch else ""
            lines.append(f"{div}{btag}: {subj} ({fac})")
        elif view_kind == "FACULTY":
            btag = f"({batch})" if batch else ""
            lines.append(f"{div}{btag}: {subj} [{rm}]")
    return "\n".join(lines)


def _apply_page_setup(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.3
    ws.page_margins.bottom = 0.3


def _embed_logo(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    for path in TRINITY_LOGO_CANDIDATES:
        if path.exists():
            try:
                img = XLImage(str(path))
                img.width = 52
                img.height = 52
                ws.add_image(img, "A1")
            except Exception:
                pass
            break


def _render_timetable_sheet(
    wb: openpyxl.Workbook,
    sheet_title: str,
    header_target_label: str,
    sub_label: str,
    term_name: str,
    version_name: str,
    cfg: dict,
    sessions: list[dict],
    view_kind: str,
    subjects_map: dict[int, Subject],
    faculty_map: dict[int, Faculty],
    footer_opts: ExportFooterOptions,
    first_sheet: bool = False,
) -> None:
    ws = wb.active if first_sheet else wb.create_sheet()
    ws.title = _safe_sheet_title(sheet_title)
    _apply_page_setup(ws)

    cols = _build_columns(cfg)
    total_cols = 2 + len(cols)  # Col A (Day/Time) + Col B (Class/Room/Sub) + period/break cols
    last_col_letter = get_column_letter(total_cols)

    # White background across header & grid
    font_header_bold = Font(name=FONT_FAMILY, size=11, bold=True, color="000000")
    font_header_sub = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
    font_grid_bold = Font(name=FONT_FAMILY, size=10, bold=True, color="000000")
    font_grid = Font(name=FONT_FAMILY, size=9, bold=False, color="000000")

    # Header Rows 1-3
    center_start = 3
    center_end = max(center_start, total_cols - 2)
    ws.merge_cells(start_row=1, start_column=center_start, end_row=1, end_column=center_end)
    ws.merge_cells(start_row=2, start_column=center_start, end_row=2, end_column=center_end)
    ws.merge_cells(start_row=3, start_column=center_start, end_row=3, end_column=center_end)

    ws.cell(1, center_start, sanitize_excel_value("Department of Electronics & Telecommunication"))
    ws.cell(2, center_start, sanitize_excel_value(term_name))
    ws.cell(3, center_start, sanitize_excel_value("KJEI's TRINITY ACADEMY OF ENGINEERING, PUNE"))

    right_col = total_cols - 1
    ws.merge_cells(start_row=1, start_column=right_col, end_row=1, end_column=total_cols)
    ws.merge_cells(start_row=2, start_column=right_col, end_row=2, end_column=total_cols)
    ws.merge_cells(start_row=3, start_column=right_col, end_row=3, end_column=total_cols)
    ws.cell(1, right_col, sanitize_excel_value(version_name))
    ws.cell(2, right_col, sanitize_excel_value(header_target_label))
    ws.cell(3, right_col, sanitize_excel_value(sub_label))

    for r in range(1, 4):
        ws.row_dimensions[r].height = 18
        for c in range(1, total_cols + 1):
            cell = ws.cell(r, c)
            cell.fill = WHITE_FILL
            cell.font = font_header_bold if r in (1, 3) else font_header_sub
            cell.alignment = Alignment(horizontal="right" if c >= right_col else "center", vertical="center")

    _embed_logo(ws)

    # Row 4-5: Table Column Headers
    ws.row_dimensions[4].height = 20
    ws.row_dimensions[5].height = 20
    ws.cell(4, 1, "Time").alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(5, 1, "Day").alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells("B4:B5")
    ws.cell(4, 2, sanitize_excel_value("Class" if view_kind in ("MASTER", "CLASS") else ("Lab" if view_kind == "LAB" else "Faculty")))

    for idx, spec in enumerate(cols, start=3):
        if spec["kind"] == "period":
            ws.merge_cells(start_row=4, start_column=idx, end_row=5, end_column=idx)
            ws.cell(4, idx, sanitize_excel_value(spec["header"]))
            ws.column_dimensions[get_column_letter(idx)].width = 19 if view_kind != "MASTER" else 24
        else:
            ws.column_dimensions[get_column_letter(idx)].width = 4.5

    ws.column_dimensions["A"].width = 13
    ws.column_dimensions["B"].width = 11

    for r in (4, 5):
        for c in range(1, total_cols + 1):
            cell = ws.cell(r, c)
            cell.fill = WHITE_FILL
            cell.font = font_grid_bold
            cell.border = GRID_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Grid Rows (Monday..Friday)
    days = cfg.get("days", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
    row_cursor = 6
    grid_start_row = row_cursor

    # Map period_no -> col_idx
    period_col_map: dict[int, int] = {}
    for idx, spec in enumerate(cols, start=3):
        if spec["kind"] == "period":
            period_col_map[spec["period_no"]] = idx

    for day_idx, day_name in enumerate(days):
        day_row = row_cursor
        ws.row_dimensions[day_row].height = 54 if view_kind != "MASTER" else 88

        c_day = ws.cell(day_row, 1, sanitize_excel_value(day_name))
        c_day.font = font_grid_bold
        c_day.alignment = Alignment(horizontal="center", vertical="center")
        c_day.border = GRID_BORDER
        c_day.fill = WHITE_FILL

        c_label = ws.cell(day_row, 2, sanitize_excel_value(sub_label))
        c_label.font = font_grid_bold
        c_label.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c_label.border = GRID_BORDER
        c_label.fill = WHITE_FILL

        day_sessions = [s for s in sessions if s["day_of_week"] == day_idx]
        merged_cols_on_row: set[int] = set()

        for idx, spec in enumerate(cols, start=3):
            if spec["kind"] == "break":
                continue
            pno = spec["period_no"]
            if idx in merged_cols_on_row:
                continue

            # Check for single multi-period practical block starting here in non-MASTER views
            starting_here = [s for s in day_sessions if s["start_period"] == pno]
            covering_here = [s for s in day_sessions if s["start_period"] <= pno < s["start_period"] + s["duration_periods"]]

            # Merge horizontally when all sessions starting here share duration > 1 and no 1h session overlaps
            span = 1
            if view_kind != "MASTER" and starting_here and len(starting_here) == len(covering_here):
                durs = {s["duration_periods"] for s in starting_here}
                if len(durs) == 1 and next(iter(durs)) > 1:
                    dur = next(iter(durs))
                    end_p = pno + dur - 1
                    end_col = period_col_map.get(end_p)
                    # Only merge if contiguous columns (no break column in between)
                    if end_col and (end_col - idx) == (dur - 1):
                        span = dur
                        ws.merge_cells(start_row=day_row, start_column=idx, end_row=day_row, end_column=end_col)
                        for mc in range(idx + 1, end_col + 1):
                            merged_cols_on_row.add(mc)

            text_val = _format_cell_lines(covering_here, view_kind) if covering_here else ""
            cell = ws.cell(day_row, idx, sanitize_excel_value(text_val))
            cell.font = font_grid
            cell.fill = WHITE_FILL
            cell.border = GRID_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for mc in range(idx + 1, idx + span):
                ws.cell(day_row, mc).border = GRID_BORDER
                ws.cell(day_row, mc).fill = WHITE_FILL

        row_cursor += 1

    grid_end_row = row_cursor - 1

    # Merge vertical BREAK columns across header row 4 through grid_end_row
    for idx, spec in enumerate(cols, start=3):
        if spec["kind"] == "break":
            ws.merge_cells(start_row=4, start_column=idx, end_row=grid_end_row, end_column=idx)
            bcell = ws.cell(4, idx, sanitize_excel_value(spec["label"]))
            bcell.font = font_grid_bold
            bcell.fill = WHITE_FILL
            bcell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for br in range(4, grid_end_row + 1):
                ws.cell(br, idx).border = GRID_BORDER
                ws.cell(br, idx).fill = WHITE_FILL

    # Optional Footer Blocks (strictly controlled by checkboxes)
    footer_row = grid_end_row + 2
    used_subject_ids = sorted({s["subject_id"] for s in sessions if s["subject_id"] is not None})
    used_faculty_ids = sorted(
        {s["faculty_id"] for s in sessions if s["faculty_id"] is not None and not s["faculty_is_external"]}
    )

    left_footer_end = footer_row
    right_footer_end = footer_row

    if footer_opts.include_subject_legend and used_subject_ids:
        ws.cell(footer_row, 1, "Subject").font = font_grid_bold
        ws.merge_cells(start_row=footer_row, start_column=2, end_row=footer_row, end_column=4)
        ws.cell(footer_row, 2, "Name of Subject").font = font_grid_bold
        for c in range(1, 5):
            ws.cell(footer_row, c).border = GRID_BORDER
            ws.cell(footer_row, c).fill = WHITE_FILL
            ws.cell(footer_row, c).alignment = Alignment(horizontal="center", vertical="center")
        r = footer_row + 1
        for sid in used_subject_ids:
            subj = subjects_map.get(sid)
            if not subj:
                continue
            ws.cell(r, 1, sanitize_excel_value(subj.short_name)).font = font_grid_bold
            ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
            ws.cell(r, 2, sanitize_excel_value(subj.name)).font = font_grid
            for c in range(1, 5):
                ws.cell(r, c).border = GRID_BORDER
                ws.cell(r, c).fill = WHITE_FILL
            r += 1
        left_footer_end = r

    if footer_opts.include_faculty_legend and used_faculty_ids:
        f_col = 6
        ws.cell(footer_row, f_col, "Initials").font = font_grid_bold
        ws.merge_cells(start_row=footer_row, start_column=f_col + 1, end_row=footer_row, end_column=total_cols)
        ws.cell(footer_row, f_col + 1, "Name of faculty").font = font_grid_bold
        for c in range(f_col, total_cols + 1):
            ws.cell(footer_row, c).border = GRID_BORDER
            ws.cell(footer_row, c).fill = WHITE_FILL
            ws.cell(footer_row, c).alignment = Alignment(horizontal="center", vertical="center")
        r = footer_row + 1
        for fid in used_faculty_ids:
            fac = faculty_map.get(fid)
            if not fac:
                continue
            ws.cell(r, f_col, sanitize_excel_value(fac.code)).font = font_grid_bold
            ws.merge_cells(start_row=r, start_column=f_col + 1, end_row=r, end_column=total_cols)
            ws.cell(r, f_col + 1, sanitize_excel_value(fac.full_name)).font = font_grid
            for c in range(f_col, total_cols + 1):
                ws.cell(r, c).border = GRID_BORDER
                ws.cell(r, c).fill = WHITE_FILL
            r += 1
        right_footer_end = r

    next_row = max(left_footer_end, right_footer_end) + 1

    if footer_opts.include_faculty_summary and used_faculty_ids:
        ws.cell(next_row, 1, "Initials").font = font_grid_bold
        ws.merge_cells(start_row=next_row, start_column=2, end_row=next_row, end_column=3)
        ws.cell(next_row, 2, "Faculty Summary").font = font_grid_bold
        ws.cell(next_row, 4, "Theory").font = font_grid_bold
        ws.cell(next_row, 5, "Practical").font = font_grid_bold
        ws.cell(next_row, 6, "Total").font = font_grid_bold
        for c in range(1, 7):
            ws.cell(next_row, c).border = GRID_BORDER
            ws.cell(next_row, c).fill = WHITE_FILL
        r = next_row + 1
        for fid in used_faculty_ids:
            fac = faculty_map.get(fid)
            if not fac:
                continue
            f_sess = [s for s in sessions if s["faculty_id"] == fid]
            th = sum(s["duration_periods"] for s in f_sess if s["session_type"] not in ("PRACTICAL", "TUTORIAL"))
            pr = sum(s["duration_periods"] for s in f_sess if s["session_type"] in ("PRACTICAL", "TUTORIAL"))
            ws.cell(r, 1, sanitize_excel_value(fac.code)).font = font_grid_bold
            ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
            ws.cell(r, 2, sanitize_excel_value(fac.full_name)).font = font_grid
            ws.cell(r, 4, th).font = font_grid
            ws.cell(r, 5, pr).font = font_grid
            ws.cell(r, 6, th + pr).font = font_grid
            for c in range(1, 7):
                ws.cell(r, c).border = GRID_BORDER
                ws.cell(r, c).fill = WHITE_FILL
            r += 1
        next_row = r + 1

    if footer_opts.include_signature_section:
        sig_row = next_row + 1
        ws.cell(sig_row, 2, "Time table In charge").font = font_header_bold
        ws.cell(sig_row, max(4, total_cols // 2), "HOD(ENTC)").font = font_header_bold
        ws.cell(sig_row, total_cols - 1, "Dean Academics").font = font_header_bold
        for c in range(1, total_cols + 1):
            ws.cell(sig_row, c).fill = WHITE_FILL


def _fetch_export_context(db: Session, version_id: int):
    version = db.query(ScheduleVersion).filter(ScheduleVersion.id == version_id).first()
    if not version:
        raise ValueError("Version not found")
    term = db.query(AcademicTerm).filter(AcademicTerm.id == version.term_id).first()
    cfg = _load_schedule_config(db)

    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == version.term_id).order_by(Division.id).all()}
    rooms = {r.id: r for r in db.query(Room).order_by(Room.code).all()}
    facs = {f.id: f for f in db.query(Faculty).order_by(Faculty.code).all()}
    subjs = {s.id: s for s in db.query(Subject).all()}
    batches = {b.id: b for b in db.query(BatchGroup).all()}

    rows = db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all()
    sessions: list[dict] = []
    for s in rows:
        div = divs.get(s.division_id)
        subj = subjs.get(s.subject_id) if s.subject_id else None
        fac = facs.get(s.faculty_id) if s.faculty_id else None
        room = rooms.get(s.room_id) if s.room_id else None
        batch = batches.get(s.practical_group_id) if s.practical_group_id else None
        sessions.append(
            {
                "id": s.id,
                "division_id": s.division_id,
                "division_name": div.name if div else "",
                "subject_id": s.subject_id,
                "subject_short_name": subj.short_name if subj else "",
                "faculty_id": s.faculty_id,
                "faculty_code": fac.code if fac else "NONE",
                "faculty_is_external": fac.is_external if fac else True,
                "room_id": s.room_id,
                "room_code": room.code if room else "",
                "practical_group_id": s.practical_group_id,
                "batch_name": batch.name if batch else None,
                "day_of_week": s.day_of_week,
                "start_period": s.start_period,
                "duration_periods": s.duration_periods,
                "session_type": s.session_type,
                "custom_label": s.custom_label,
            }
        )

    return version, term, cfg, divs, rooms, facs, subjs, sessions


def _wb_to_bytes(wb: openpyxl.Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_master_or_class_excel(
    db: Session,
    version_id: int,
    mode: str,  # master | class-individual | class-consolidated
    division_id: int | None,
    footer_opts: ExportFooterOptions,
) -> tuple[bytes, str]:
    version, term, cfg, divs, rooms, facs, subjs, sessions = _fetch_export_context(db, version_id)
    wb = openpyxl.Workbook()
    term_name = term.name if term else "Academic Term"

    if mode == "master":
        _render_timetable_sheet(
            wb, "Master Timetable", "MASTER TIME TABLE", "ALL CLASSES", term_name, version.name,
            cfg, sessions, "MASTER", subjs, facs, footer_opts, first_sheet=True,
        )
        return _wb_to_bytes(wb), f"ENTC_Master_Timetable_v{version.id}.xlsx"

    if mode == "class-individual":
        div = divs.get(division_id) if division_id else next(iter(divs.values()), None)
        if not div:
            raise ValueError("Division not found")
        div_sess = [s for s in sessions if s["division_id"] == div.id]
        home = rooms.get(div.home_room_id).code if div.home_room_id and div.home_room_id in rooms else ""
        sub_label = f"{div.name}\n{home}".strip()
        _render_timetable_sheet(
            wb, div.name, f"{div.name} TIME TABLE", sub_label, term_name, version.name,
            cfg, div_sess, "CLASS", subjs, facs, footer_opts, first_sheet=True,
        )
        return _wb_to_bytes(wb), f"ENTC_{div.name}_Timetable_v{version.id}.xlsx"

    # class-consolidated
    for idx, div in enumerate(divs.values()):
        div_sess = [s for s in sessions if s["division_id"] == div.id]
        home = rooms.get(div.home_room_id).code if div.home_room_id and div.home_room_id in rooms else ""
        sub_label = f"{div.name}\n{home}".strip()
        _render_timetable_sheet(
            wb, div.name, f"{div.name} TIME TABLE", sub_label, term_name, version.name,
            cfg, div_sess, "CLASS", subjs, facs, footer_opts, first_sheet=(idx == 0),
        )
    return _wb_to_bytes(wb), f"ENTC_All_Classes_Timetable_v{version.id}.xlsx"


def export_lab_excel(
    db: Session,
    version_id: int,
    mode: str,  # lab-individual | lab-consolidated
    room_id: int | None,
    footer_opts: ExportFooterOptions,
) -> tuple[bytes, str]:
    version, term, cfg, _, rooms, facs, subjs, sessions = _fetch_export_context(db, version_id)
    wb = openpyxl.Workbook()
    term_name = term.name if term else "Academic Term"
    labs = [r for r in rooms.values() if r.room_type == "LAB" and r.active]

    if mode == "lab-individual":
        lab = rooms.get(room_id) if room_id else (labs[0] if labs else None)
        if not lab:
            raise ValueError("Laboratory not found")
        lab_sess = [s for s in sessions if s["room_id"] == lab.id]
        _render_timetable_sheet(
            wb, f"Lab {lab.code}", f"LAB {lab.code} TIME TABLE", lab.code, term_name, version.name,
            cfg, lab_sess, "LAB", subjs, facs, footer_opts, first_sheet=True,
        )
        return _wb_to_bytes(wb), f"ENTC_Lab_{lab.code}_Timetable_v{version.id}.xlsx"

    for idx, lab in enumerate(labs):
        lab_sess = [s for s in sessions if s["room_id"] == lab.id]
        _render_timetable_sheet(
            wb, f"Lab {lab.code}", f"LAB {lab.code} TIME TABLE", lab.code, term_name, version.name,
            cfg, lab_sess, "LAB", subjs, facs, footer_opts, first_sheet=(idx == 0),
        )
    return _wb_to_bytes(wb), f"ENTC_All_Labs_Timetable_v{version.id}.xlsx"


def export_faculty_excel(
    db: Session,
    version_id: int,
    mode: str,  # faculty-individual | faculty-consolidated
    faculty_id: int | None,
    footer_opts: ExportFooterOptions,
) -> tuple[bytes, str]:
    version, term, cfg, _, _, facs, subjs, sessions = _fetch_export_context(db, version_id)
    wb = openpyxl.Workbook()
    term_name = term.name if term else "Academic Term"
    dept_facs = [f for f in facs.values() if not f.is_external and f.active]

    if mode == "faculty-individual":
        fac = facs.get(faculty_id) if faculty_id else (dept_facs[0] if dept_facs else None)
        if not fac or fac.is_external:
            raise ValueError("Department faculty not found")
        f_sess = [s for s in sessions if s["faculty_id"] == fac.id]
        _render_timetable_sheet(
            wb, fac.code, f"{fac.code} TIME TABLE", fac.code, term_name, version.name,
            cfg, f_sess, "FACULTY", subjs, facs, footer_opts, first_sheet=True,
        )
        return _wb_to_bytes(wb), f"ENTC_Faculty_{fac.code}_Timetable_v{version.id}.xlsx"

    for idx, fac in enumerate(dept_facs):
        f_sess = [s for s in sessions if s["faculty_id"] == fac.id]
        _render_timetable_sheet(
            wb, fac.code, f"{fac.code} TIME TABLE", fac.code, term_name, version.name,
            cfg, f_sess, "FACULTY", subjs, facs, footer_opts, first_sheet=(idx == 0),
        )
    return _wb_to_bytes(wb), f"ENTC_All_Faculty_Timetable_v{version.id}.xlsx"
