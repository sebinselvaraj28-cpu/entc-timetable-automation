# Department Timetable Automation System (E&TC)

Automated departmental timetable generation, live conflict validation, adaptive mid-semester rescheduling, and multi-format export system built for **KJEI's Trinity Academy of Engineering, Pune — Electronics & Telecommunication Department (A.Y. 2026-27 Term-II)**.

## Architecture

- **`backend/` (FastAPI + SQLAlchemy + Google OR-Tools CP-SAT):**
  - `app/models/`: Normalized SQLite/PostgreSQL-ready schema (`AcademicTerm`, `Division`, `PracticalGroup`, `Faculty`, `FacultyCommitment`, `Room`, `Subject`, `SubjectRoomPreference`, `TimeSlot`, `SpecialActivity`, immutable `LoadSheetUpload` & `LoadSheetRow`, `DataCorrection`, `TeachingRequirement`, `ScheduleVersion`, `ScheduledSession`, `UnscheduledRequirement`, `ChangeRequest`, `User`, `AuditLog`).
  - `app/seed/term2_seed.py`: Validated Term-II seed dataset (`17` faculty, `41` immutable raw rows, `5` divisions: `SE-A`, `SE-B`, `TE-A`, `TE-B`, combined `BE`, `12` fixed SE/TE batches + `4` provisional editable BE groups, `5` classrooms + `7` labs with learned suitability rules, and Mon–Fri `P1–P7` bell schedule).
  - `app/engine/`: Pure Python + OR-Tools CP-SAT decoupled solver (`solve_timetable`, `validate_schedule`, `compute_occupancy_metrics`) with zero FastAPI/SQLAlchemy/React imports.
  - `app/services/`: Load-sheet `.xlsx` parser & previewer, single-source-of-truth projections deriving all 11 views from `ScheduledSession`, multi-sheet formatted `openpyxl` Excel exporter, landscape `ReportLab` PDF exporter.
- **`frontend/` (Next.js + React + TypeScript + Tailwind CSS):**
  - Light academic theme with 15 navigation views covering Master Timetable, 5 Division views, Faculty & Lab views, 4-Metric Occupancy & 7-Way Cross-Check, Subject-Hours & Unscheduled overflow reports, Load Sheet upload & immutable raw view, Corrections & `VMJ / PG` attribution resolver, BE Operational Groups workbench, Rooms/Suitability editor, Commitments & P7 Fixed Activities, Mid-Semester Hours Revision & Diff preview, and Exports/Backups/Audit.

## Running Locally

### Backend (`http://127.0.0.1:8000`)
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend (`http://127.0.0.1:3000`)
```powershell
npm run dev --prefix frontend
```

### Tests
```powershell
backend\.venv\Scripts\pytest.exe tests -v
```

## Key Term-II Departmental Rules Implemented

1. **Master = Single Source of Truth:** All division, faculty, lab, occupancy, conflict, and export views derive strictly from `ScheduledSession`.
2. **P7 (`15:45–16:30`, 45m) Strictly Outside Generation Scope:** Regular scheduling runs strictly inside `P1–P6` (`30` slots/week).
3. **`SE-A` (33h) & `SE-B` (34h) Overflow Handling:** Prioritizes compulsory syllabus subjects & practicals into 30 `P1–P6` slots (`TE-A 30/30`, `TE-B 30/30`, `BE COMPLETE`) and lists overflow explicitly in Unscheduled Requirements.
4. **Provisional `VMJ / PG` Guard:** Single 1h `SE-A` Marathi lecture conservatively blocks both `VMJ` and `PG` until resolved.
5. **Independent 4-Metric Tracking:** Tracks Faculty Workload, Division Occupancy, Batch/Group Occupancy, and Room Occupancy separately.
