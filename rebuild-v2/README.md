# ENTC Timetable Automation — V2 (Isolated Rebuild)

A clean, modular, fast second-generation academic timetable automation system for the Electronics & Telecommunication (ENTC) department.

> **Isolation Notice:** This directory (`rebuild-v2/`) is developed on branch `refactor/isolated-v2` and is completely isolated from the V1 production application and database.

## Architecture

```
rebuild-v2/
├── backend/         # FastAPI + SQLAlchemy 2.x + Alembic + OR-Tools CP-SAT + openpyxl
├── frontend/        # Next.js 15 App Router + React 19 + TypeScript + Tailwind CSS v4
├── documentation/   # Audit, Security Audit, Performance Report
├── tests/           # Cross-stack integration & verification scripts
├── scripts/         # Local dev & migration helper scripts
└── .env.example     # Safe environment template
```

### Core Destinations
- `/` — **Timetable**: Master, Class (`SE-A`, `SE-B`, `TE-A`, `TE-B`, `BE`), Faculty, Classroom Utilization Heatmap, and Laboratory Utilization Heatmap.
- `/setup` — **Setup**: Faculty, Subjects, Classes & Batches, Rooms & Labs, and Academic Load Verification.
- `/generate` — **Generate**: Automatic CP-SAT generation, Blank Manual Builder, and Draft/Review/Published/Archived version lifecycle.
- `/export` — **Export**: Reference-faithful Black & White `Times New Roman` Excel workbooks (Master/Class, Labs, Faculty) with optional footer checkboxes.
- `/settings` — **Settings**: Schedule timings, Break bands, and flexible `P7` duration/locking.

## Local Setup (Coming in Phases 2–7)

### Backend
```bash
cd rebuild-v2/backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd rebuild-v2/frontend
npm install
npm run dev
```
