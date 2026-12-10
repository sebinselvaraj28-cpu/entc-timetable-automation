# Existing System Audit — ENTC Timetable Automation (V1 / V18 Baseline)

**Branch:** `refactor/isolated-v2` (branched from `main` at commit `8c8779b`)  
**Scope:** Strictly read-only architectural, functional, security, and performance audit of the V1 application prior to building V2 inside `rebuild-v2/`.

---

## 1. Existing Architecture

The existing repository follows a decoupled FastAPI + Next.js + SQLAlchemy + Google OR-Tools CP-SAT architecture, though years of iterative upgrades (`V14` -> `V18`) introduced substantial monolithic coupling and overlapping modules:

- **Backend (`backend/app/`):**
  - Entry point: `main.py` (`61` lines) configuring CORS and 5 routers under `/api/v1` + `/health`.
  - API layer: `api/v1/{auth,academics,curriculum,loadsheet,timetable}.py` exposing **94 OpenAPI paths / 102 HTTP operations** (`timetable.py` alone is `1,341` lines; `academics.py` is `926` lines).
  - Pure scheduling engine (`engine/`): `contracts.py` (`507` lines), `solver.py` (`1,556` lines), `validator.py` (`1,785` lines). Cleanly decoupled from FastAPI/SQLAlchemy ORM via Pydantic snapshot models (`SolverInput`, `SolverOutput`).
  - Service layer (`services/`): 10 service files (`builder_service.py` `985`, `curriculum_service.py` `1,310`, `editor_service.py` `1,124`, `exporter.py` `1,459`, `faculty_service.py` `486`, `handmade_importer.py` `749`, `loadsheet_parser.py` `148`, `p7_service.py` `839`, `scheduler_bridge.py` `986`, `timetable_views.py` `404`, `v18_consolidation.py` `686`).
  - Persistence (`models/` + `seed/`): `24` SQLAlchemy ORM tables across `academic.py`, `loadsheet.py`, `schedule.py`, and `system.py`, initialized via `seed/init_db.py` + `seed/term2_seed.py`.
- **Frontend (`frontend/src/`):**
  - Next.js 15 App Router + React 19 + Tailwind CSS v4 + `lucide-react`.
  - **Monolithic UI shell:** `frontend/src/app/page.tsx` spans **3,163 lines**, manages **59 `useState` hooks**, and switches across **20 inline view branches (`activeNav === ...`)** via client-side navigation instead of route-based pages.
  - Large single components: `RoomUtilizationHeatmap.tsx` (`1,746` lines), `ManualBuilderPanel.tsx` (`1,435` lines), `AdminPanels.tsx` (`1,044` lines), `SessionModal.tsx` (`994` lines), `ExportCentrePanel.tsx` (`958` lines), `TimetableGrid.tsx` (`951` lines).
- **Tests (`tests/`):** 10 pytest suites covering engine rules, API integration, heatmap isolation, `NONE` faculty handling, smart editing, exports, manual builder, UI restoration, and V18 consolidation.

---

## 2. Important Dependencies

- **Backend (`backend/requirements.txt`):** `fastapi>=0.115.0`, `uvicorn[standard]>=0.32.0`, `pydantic>=2.9.0`, `pydantic-settings>=2.6.0`, `sqlalchemy>=2.0.35`, `psycopg2-binary>=2.9.9`, `ortools>=9.11.4210`, `openpyxl>=3.1.5`, `pandas>=2.2.3`, `reportlab>=4.2.5`, `python-multipart>=0.0.12`, `PyJWT>=2.9.0`, `pytest>=8.3.0`, `httpx>=0.27.2`.
- **Frontend (`frontend/package.json`):** `next@^15.3.2`, `react@^19.1.0`, `react-dom@^19.1.0`, `lucide-react@^0.511.0`, `clsx@^2.1.1`, `tailwind-merge@^3.3.0`, `tailwindcss@^4.1.6`, `typescript@^5.8.3`.
- **Notable dependency observation:** Passwords are hashed via stdlib `hashlib.pbkdf2_hmac` (no `argon2-cffi` or `passlib`), and no database migration tool (`alembic`) is present.

---

## 3. Existing Database Schema

Inspected directly via SQLAlchemy models and `backend/timetable.db` (**24 tables**):

- **Academic setup:** `academic_terms` (1), `rooms` (12: 5 classrooms `326,325,331,328,321` + 7 labs `202,204,329,329A,333,333A,334`), `divisions` (5: `SE-A, SE-B, TE-A, TE-B, BE`), `subjects` (25), `practical_groups` (19), `faculty` (17), `faculty_absences`, `faculty_commitments`, `subject_room_preferences` (49), `time_slots` (35), `special_activities` (25).
- **Load & Curriculum:** `load_sheet_uploads` (1), `load_sheet_rows` (41), `data_corrections` (7), `teaching_requirements` (68).
- **Scheduling & History:** `schedule_versions` (4), `scheduled_sessions` (741), `unscheduled_requirements` (5), `faculty_substitutions`, `schedule_command_history` (14), `change_requests`.
- **System & Auth:** `users` (5), `audit_logs` (451), `system_settings` (12).
- **Schema gaps (Confirmed):**
  - Zero Alembic migrations; `init_db.py` runs `_ensure_upgrade_columns()` using `PRAGMA table_info` / `ALTER TABLE` which returns immediately if `engine.dialect.name != "sqlite"`, meaning non-SQLite (PostgreSQL/Neon) schemas receive no incremental column upgrades.
  - **16 of 24 tables have zero explicit secondary indexes** (`explicit_indexes=0`), including hot tables `scheduled_sessions`, `teaching_requirements`, `schedule_versions`, `audit_logs`, and `subject_room_preferences`.

---

## 4. Existing Scheduling Workflow

1. **Seed / Load Sheet Intake:** Academic terms, divisions, rooms, faculty, subjects, and raw load rows populate `TeachingRequirement` records with `DataCorrection` overrides (including provisional `VMJ / PG` Marathi attribution).
2. **Global / Scoped CP-SAT Solving (`solver.py` + `scheduler_bridge.py`):**
   - `build_solver_input_from_db()` serializes DB entities into `SolverInput`.
   - `solve_timetable()` places `THEORY` (`1h`) and `PRACTICAL`/`TUTORIAL` (`2h` or `1h`) across Mon–Fri `P1–P6` (`P7` held separate via `SpecialActivity` + `timetable_schedule_config`).
   - Enforces max 2 practical blocks/day/division, min 3 lecture-only mornings (`P1 & P2` non-practical) per division, remaining 2 days permitting morning practicals, zero faculty/lab/classroom clashes, locked block preservation, `INDEPENDENT` vs `COORDINATED` batch modes (`AEC-282-ETC` Marathi & `VSE-281-ETC` ESDL independent batch scheduling), and `NONE` external faculty exclusion from department faculty clashes/workload.
3. **Interactive Editing & Cascading (`editor_service.py`):** Supports drag-and-drop `evaluate_move_impact` (`GREEN` / `YELLOW` / `RED`), coordinated lab block moves via `sync_group_id`, 1+1 practical splitting/merging via `split_group_id`, cascading resolution (`solve_cascading_move` / `solve_conflict_resolution`), and DB-persisted Undo/Redo (`ScheduleCommandHistory`).
4. **Live Projections & Validation (`timetable_views.py` + `validator.py`):** `build_version_projections()` derives Master, Class, Faculty, Lab, Classroom utilization, Lab utilization, Occupancy, Unscheduled, Subject-Hours, and Cross-Check metrics from `ScheduledSession`.

---

## 5. Existing API Contracts

- **94 paths / 102 operations** across 5 routers:
  - `/api/v1/auth`: `POST /login`, `GET /me`, `POST /logout` (`3` routes).
  - `/api/v1/loadsheet`: raw rows, Excel upload preview/apply, corrections, Marathi attribution, requirements (`7` routes).
  - `/api/v1/curriculum`: verification extract/compare/approve/reset, constraints, subjects CRUD/archive, capacity impact, builder palette (`14` routes).
  - `/api/v1/academics` (root prefix `/api/v1/...`): faculty CRUD, absences, substitution suggestions, workload thresholds, commitments, rooms availability/preferences, groups CRUD, settings, P7 config/lock, SQLite backup, signatory & export preferences, audit log (`31` routes).
  - `/api/v1/timetable`: versions CRUD, generate, draft/pipeline/publish/restore/duplicate/rename, session move/edit/create/delete, lock/batch-lock, split/merge practical, undo/redo, cascading conflict resolution, P7 block lock/replace, experimental advanced test mode, scoped regenerate, manual blank builder placement, change requests, handmade workbook import preview/commit, and separate Master/Class/Common-Lab/Individual-Lab/Individual-Faculty/Consolidated-Faculty/PDF export endpoints (`47` operations; emits a duplicate FastAPI `operation_id` warning on `resolve_conflict_endpoint`).

---

## 6. Existing Authentication Flow

- **Token Mechanism (`core/security.py`, `api/v1/auth.py`):** OAuth2 Bearer JWT (`HS256`, PyJWT), 720-minute (`12h`) expiration, stored client-side in browser `localStorage` (`entc_tt_token` in `frontend/src/lib/api.ts`).
- **Role Check:** Only `ADMIN` users are allowed through `get_current_user` (`user.role != "ADMIN"` raises HTTP 403) and `_ensure_non_admin_disabled()` deactivates non-admin rows on startup, even though several endpoints still wrap `require_roles("ADMIN", "COORDINATOR", "HOD")` and the ORM has faculty/viewer roles.
- **OpenAPI Security Audit (Confirmed):** `101` of `102` operations enforce `get_current_user` or `require_roles`; only `POST /api/v1/auth/login` and `GET /health` are unauthenticated.

---

## 7. Existing Deployment Architecture

- Git commit `8c8779b` (`Configure project for Render, Vercel, and Neon cloud deployment`) relies on runtime environment variables:
  - `DATABASE_URL` in `backend/app/core/database.py` (normalizing `postgres://` -> `postgresql://` for Render/Neon PostgreSQL or defaulting to local SQLite `backend/timetable.db`).
  - `FRONTEND_URL` in `backend/app/main.py` appended dynamically to CORS allowed origins alongside `localhost:3000` / `127.0.0.1:3000`.
  - `NEXT_PUBLIC_API_URL` in `frontend/src/lib/api.ts` (defaulting to `http://localhost:8000`).
  - Local repo does not store `render.yaml`, `vercel.json`, or committed `.env` secrets.

---

## 8. Confirmed Redundant Features & Technical Debt

- **Monolithic UI (`page.tsx`, 3,163 lines / 20 nav modes):** Combines overview, master, classes, faculty, labs, builder, generator, importer, subjects, load manager, versions, exports, testmode, validation, and settings in one file.
- **Overlapping legacy workflows:**
  - `advanced_test_version` / experimental test mode + `scoped_preview` + one-off `v18_consolidation.py` (`686` lines) + `ChangeRequest` approval workflow (when `ADMIN` is the sole permitted user, `0` rows in `change_requests`).
  - Duplicate SQLite backup files accumulating in `backend/backups/` (~6.7 MB each) and 35+ helper/migration scripts left in `scratch/`.
  - Dead/inconsistent RBAC strings (`COORDINATOR`, `HOD`, `VIEWER`) despite hard `ADMIN`-only enforcement.
  - Non-portable SQLite-specific backup endpoint (`import sqlite3` inside `academics.py`) and SQLite-only PRAGMA migrations inside `init_db.py`.

---

## 9. Important Functionality That Must Be Preserved in V2

- All **5 divisions** (`SE-A`, `SE-B`, `TE-A`, `TE-B`, combined `BE`) and configurable divisions/batches (`FIXED_BATCH` vs `OPERATIONAL_GROUP`).
- Strict **scheduling rules**:
  - Maximum `2` practical slots/day per class.
  - Minimum `3` genuine lecture-only mornings (`P1` and `P2` lectures, no morning practicals or empty morning gaps) per class.
  - Morning practicals allowed only on the remaining `2` days.
  - `0` faculty, lab, or classroom clashes; breaks strictly non-teaching.
- **`NONE` external faculty handling:** Counts toward class hours & displays `NONE`, never toward departmental faculty workload or clash checks.
- **Classroom-based practicals allowed** without capacity/suitability rejection; separate **Classroom Utilization Heatmap** vs **Lab Utilization Heatmap** (`50%` configurable threshold).
- **Independent batch blocks** (e.g., Marathi / ESDL `A1`/`A3` movable independently) alongside **coordinated common lab blocks** (`sync_group_id`) and **1+1 split practicals** (`split_group_id`).
- **Session & Slot Locking** (individual block lock, batch/coordinated lock, multi-select lock, entire-P7 vs individual-P7 lock).
- **Flexible P7 slot configuration** (`30m` / `45m` / custom) and **vertical BREAK columns** inside Day-Row x Time-Column grids.
- **Blank Build-From-Scratch Manual Builder** with curriculum verification, subject/activity palette (`APT` etc.), and cascading conflict resolution.
- **V16 modern visual web UI** cleanly separated from **black-and-white official Excel exports** (`Times New Roman`, Trinity crest, separate Master/Class, Common/Individual Labs, Individual/Consolidated Faculty workbooks, optional footer checkboxes, ZERO validation/metrics sheets).
- **Draft -> Ready for Review -> Published -> Archived** version lifecycle & rollback/compare.

---

## 10. Security Weaknesses (Confirmed from Code)

1. **Hardcoded weak `SECRET_KEY` fallback (`backend/app/core/config.py:15`):** Defaults to `"entc-timetable-dev-secret-change-in-production-2026"` if unset; insecure if deployed without explicit secret override.
2. **Legacy PBKDF2-HMAC-SHA256 password hashing (`backend/app/core/security.py:39`):** Uses `100,000` iterations of SHA-256 instead of modern memory-hard `Argon2id`. Default seeded admin credentials `"admin" / "admin123"` (`term2_seed.py:656`) are created automatically without forced password rotation.
3. **Volatile in-memory token revocation (`backend/app/core/security.py:17-26`):** `_REVOKED_TOKENS` is a process-local `set()` that wipes all logged-out tokens on restart AND executes `_REVOKED_TOKENS.clear()` whenever length exceeds `4096`, re-enabling previously revoked non-expired JWTs.
4. **No login rate limiting / lockout (`backend/app/api/v1/auth.py`):** Unlimited password guessing attempts allowed on `/api/v1/auth/login`.
5. **No refresh token mechanism / 12-hour static JWTs (`720` min)** stored in `localStorage` (`frontend/src/lib/api.ts:6`).
6. **Excel upload resource & validation gaps (`api/v1/loadsheet.py`, `api/v1/timetable.py`, `api/v1/curriculum.py`):** Reads unbounded `await file.read()` into RAM with no max byte cap or ZIP/MIME structural validation before `openpyxl.load_workbook`.
7. **Excel formula injection risk (`backend/app/services/exporter.py`):** Cell strings from user/DB input (`custom_label`, subject names, faculty names, footnotes) are written directly via `ws.cell(r, c, value)` without escaping leading `=`, `+`, `-`, `@`, `\t`, or `\r`.
8. **Permissive CORS headers/methods (`backend/app/main.py:47-48`):** Uses `allow_methods=["*"]` and `allow_headers=["*"]` alongside `allow_credentials=True`.
9. **Potential N+1 / duplicate operation warning:** `resolve_conflict_endpoint` produces duplicate OpenAPI operation ID warnings at startup.

---

## 11. Performance Bottlenecks (Confirmed from Code)

1. **Repeated un-cached projection recomputation:** `build_version_projections()` (`timetable_views.py`) queries 11 ORM tables sequentially (`ScheduleVersion`, `ScheduledSession`, `UnscheduledRequirement`, `Division`, `Faculty`, `Room`, `Subject`, `PracticalGroup`, `TimeSlot`, `SpecialActivity`, `TeachingRequirement`), calls `build_solver_input_from_db()` (which re-queries many of the same tables), and executes full O(V) `validate_schedule` + `compute_occupancy_metrics` + `compute_room_utilization` synchronously on **every** grid load, edit, conflict check, preview, and **9 separate export functions** inside `exporter.py`.
2. **Missing DB indexes on all hot foreign keys:** 16 of 24 SQLite tables have zero secondary indexes (`scheduled_sessions.version_id`, `scheduled_sessions.division_id`, `scheduled_sessions.faculty_id`, `teaching_requirements.term_id`, `audit_logs.term_id`, etc. trigger full table scans as history grows).
3. **Frontend monolith re-render & bundle weight:** `page.tsx` (`3,163` lines, `59` state hooks) houses 20 dashboard modules on one route without code-splitting (`next/dynamic` or App Router sub-routes).
4. **Default SQLAlchemy pooling (`backend/app/core/database.py:19-24`):** Uses default QueuePool without explicit `pool_size`, `max_overflow`, or `pool_recycle` tuning for serverless/managed PostgreSQL.

---

## 12. Migration & Compatibility Risks

- **PostgreSQL vs SQLite divergence:** Because `init_db.py` skips `_ensure_upgrade_columns()` outside SQLite and `academics.py` backup directly imports `sqlite3`, migrating V1 databases to PostgreSQL requires proper Alembic migrations and engine-agnostic JSON/version snapshot backups instead of raw SQLite `.db` file copies.
- **V1 Production Protection:** V2 must isolate all tables/SQLite DBs (using a separate local `rebuild-v2/backend/timetable_v2.db` or local Postgres instance configured via `.env`) and preserve all V1 data formats when reading reference files from `reference-data/`.
- **Engine Contract Compatibility:** Preserving pure Pydantic `SolverInput` / `SolverOutput` contracts in `rebuild-v2/backend/app/engine/` allows importing/adapting the proven CP-SAT solver & validator with minimal regression risk while cleanly modularizing the web, API, and export layers around it.
