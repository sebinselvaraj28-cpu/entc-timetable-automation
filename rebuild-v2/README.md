# ENTC Timetable Automation — V2 (Isolated Rebuild)

A clean, modular, fast second-generation academic timetable automation system for the Electronics & Telecommunication (ENTC) department.

> **Isolation Notice:** Developed exclusively inside `rebuild-v2/` on branch `refactor/isolated-v2`. Production `main`, V1 `backend/`, V1 `frontend/`, and the production Neon database remain completely untouched.

---

## Architecture

```
rebuild-v2/
├── backend/
│   ├── app/
│   │   ├── api/routes/          # Modular auth, setup, timetable, export routes
│   │   ├── core/                # Config, SQLAlchemy engine/pooling, Argon2id + JWT security
│   │   ├── engine/              # Preserved OR-Tools CP-SAT solver, contracts, validator
│   │   ├── models/              # Normalized, indexed SQLAlchemy 2.x ORM models
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   └── services/            # Seed bootstrap, timetable service, B&W Excel exporter
│   ├── migrations/              # Alembic versioned migrations
│   ├── tests/                   # Backend, scheduling, export, integration pytest suites
│   ├── alembic.ini
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── app/                 # Modular App Router: /, /setup, /generate, /export, /settings
│       ├── components/          # AppShell, AuthGate, TimetableGrid, SessionEditModal, UtilizationHeatmap
│       ├── lib/                 # Centralized API client + Auth context
│       ├── types/               # TypeScript domain models
│       └── __tests__/           # Vitest + React Testing Library UI tests
├── documentation/
│   ├── EXISTING_SYSTEM_AUDIT.md
│   ├── SECURITY_AUDIT.md
│   ├── PERFORMANCE_REPORT.md
│   └── FUTURE_MIGRATION_PLAN.md
├── scripts/
│   └── benchmark_v2.py
├── .env.example
└── README.md
```

---

## Prerequisites

- Python `3.11+` (tested with `3.13.5`)
- Node.js `20+` and `npm`

---

## Local Installation & Running

### 1. Backend (FastAPI + SQLite local / PostgreSQL-ready)
```bash
cd rebuild-v2/backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
Admin login: username `admin`. Set `INITIAL_ADMIN_PASSWORD` before the first start; no account is created without it. An account already created with the old default keeps that password until changed.

### 2. Frontend (Next.js 15 App Router)
```bash
cd rebuild-v2/frontend
npm install
copy .env.example .env.local
npm run dev
```
Open `http://localhost:3000`.

---

## Running Tests & Production Builds

### Backend & Integration Tests (`pytest`)
```bash
cd rebuild-v2/backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Tests, Typecheck & Build
```bash
cd rebuild-v2/frontend
npm test
npm run typecheck
npm run build
```

---

## Future Cloud Deployment (When Approved)

- **Backend (Render):** Root Directory `rebuild-v2/backend`, Build `pip install -r requirements.txt && alembic upgrade head`, Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Set `ENVIRONMENT=production`, `SECRET_KEY` (>=32 chars), `DATABASE_URL` (new Neon branch/DB), `FRONTEND_URL`, and `INITIAL_ADMIN_PASSWORD`.
- **Frontend (Vercel):** Root Directory `rebuild-v2/frontend`, Build `npm run build`. Set `NEXT_PUBLIC_API_URL` to the Render backend URL.

---

## Known Limitations

- `LoginRateLimiter` uses per-process memory; multi-worker deployments should swap in Redis-backed rate limiting.
- Access tokens are stored in `sessionStorage` rather than `HttpOnly` cookies (works cleanly cross-origin with Render + Vercel).
- `npm audit` reports a transitive `postcss <= 8.5.22` advisory inside `next@15.5.29` requiring a major `next@16.x` upgrade.
- PDF export is omitted in V2 in favor of print-ready landscape `.xlsx` exports matching the official college reference format.
