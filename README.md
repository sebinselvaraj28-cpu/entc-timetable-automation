# ENTC Timetable Automation — V2

A clean, modular, fast second-generation academic timetable automation system for the Electronics & Telecommunication (ENTC) department.

---

## Architecture

```
.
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
├── documentation/               # System audit, security audit, performance & migration docs
├── reference-data/              # Reference college timetable & syllabus inputs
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
cd backend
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
cd frontend
npm install
copy .env.example .env.local
npm run dev
```
Open `http://localhost:3000`.

---

## Running Tests & Production Builds

### Backend & Integration Tests (`pytest`)
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Tests, Typecheck & Build
```bash
cd frontend
npm test
npm run typecheck
npm run build
```

---

## Cloud Deployment (Render, Vercel & Neon)

- **Backend (Render):** Root Directory `backend`, Build `pip install -r requirements.txt`, Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, Health Check `/health`. Set `ENVIRONMENT=production`, `SECRET_KEY` (>=32 chars), `DATABASE_URL` (Neon PostgreSQL), `FRONTEND_URL` (Vercel URL), and `INITIAL_ADMIN_PASSWORD`.
- **Frontend (Vercel):** Root Directory `frontend`, Build `npm run build`. Set `NEXT_PUBLIC_API_URL` to the Render backend URL.
