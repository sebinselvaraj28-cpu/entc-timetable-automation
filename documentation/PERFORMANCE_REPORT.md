# Performance Report — ENTC Timetable Automation V2

**Measurement Environment:** Windows local execution inside `rebuild-v2/` using `scripts/benchmark_v2.py` (SQLite WAL mode, FastAPI `TestClient`) and Next.js 15 production build (`next build`).

---

## 1. Backend Latency Measurements (`scripts/benchmark_v2.py`)

Measured directly on the seeded 5-division ENTC dataset (`SE-A`, `SE-B`, `TE-A`, `TE-B`, `BE`, 12 rooms, 13 faculty, 22 load entries):

| Operation / Endpoint | HTTP Status | Measured Time | Payload Size | Notes |
|---|---:|---:|---:|---|
| `GET /health` | `200` | `8.41 ms` | — | Lightweight health check |
| `POST /api/v1/auth/login` | `200` | `114.04 ms` | — | Includes Argon2id verification + JWT issuance + audit log |
| `POST /api/v1/timetable/generate` | `200` | `6,548.57 ms` | — | OR-Tools CP-SAT `solve_time_ms = 6,387 ms` (capped at `20.0s`) |
| `GET /api/v1/timetable/versions/1/sessions` | `200` | `23.26 ms` | `29,241 B` | Indexed query on `ix_sessions_version_day_period` |
| `GET /api/v1/timetable/versions/1/validate` | `200` | `30.21 ms` | `71 B` | Conflict & academic rule verification |
| `GET /api/v1/timetable/versions/1/heatmaps/classrooms` | `200` | `32.22 ms` | `23,024 B` | Isolated 5-classroom utilization grid |
| `GET /api/v1/timetable/versions/1/heatmaps/labs` | `200` | `26.89 ms` | `31,787 B` | Isolated 7-lab utilization grid |
| `GET /api/v1/export/versions/1/classes?mode=class-consolidated` | `200` | `1,896.74 ms` | `531,471 B` | 5-sheet reference-styled `.xlsx` workbook |
| `GET /api/v1/export/versions/1/labs?mode=lab-consolidated` | `200` | `3,362.90 ms` | `740,857 B` | 7-sheet reference-styled `.xlsx` workbook |
| `GET /api/v1/export/versions/1/faculty?mode=faculty-consolidated` | `200` | `4,084.49 ms` | `1,266,548 B` | 12-sheet departmental faculty `.xlsx` workbook |

---

## 2. Frontend Bundle & Code-Splitting Measurements (`next build`)

Compared to V1's single 3,163-line monolithic `page.tsx`, V2 splits routes via Next.js App Router:

| Route | Route JS Size | First Load JS | Purpose |
|---|---:|---:|---|
| `/` | `7.04 kB` | `110 kB` | Timetable Grid, Session Editor, Lazy Classroom/Lab Heatmaps |
| `/setup` | `4.20 kB` | `107 kB` | 5-tab Academic Setup & Load Verification |
| `/generate` | `4.74 kB` | `108 kB` | CP-SAT Auto-Generation, Blank Manual Builder, Version Lifecycle |
| `/export` | `3.57 kB` | `106 kB` | Separated Excel Export Categories & Footer Checkboxes |
| `/settings` | `2.81 kB` | `106 kB` | Flexible `P7` & Break Timings |
| Shared Baseline | — | `103 kB` | Shared framework & AppShell navigation |

---

## 3. Optimizations Applied

1. **Secondary Database Indexes (14 tables):** Added composite indexes (`ix_sessions_version_day_period`, `ix_sessions_version_division`, `ix_sessions_version_faculty`, `ix_sessions_version_room`, `ix_revoked_tokens_jti`, etc.) to prevent full-table scans on grid retrieval and token checks.
2. **PostgreSQL Connection Pooling:** Configured `pool_size=5`, `max_overflow=10`, `pool_recycle=1800`, and `pool_pre_ping=True` in `database.py` for Neon/managed PostgreSQL.
3. **Lazy Heatmap Fetching on `/`:** Classroom and Laboratory heatmap endpoints are fetched only when the user selects the `Classroom` or `Laboratory` tab rather than on every initial page load or version switch.
4. **CP-SAT Time Guard:** `SOLVER_MAX_TIME_SECONDS` defaults to `20.0s` so solves stay well inside cloud HTTP gateway timeouts.
