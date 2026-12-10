# Future Production Migration Plan (V1 -> V2)

This document outlines how to transition from the existing V1 database to V2 **without modifying or risking the live V1 production database during V2 development**.

## 1. Schema Management Strategy
- V2 uses **Alembic** (`rebuild-v2/backend/migrations/`) instead of `Base.metadata.create_all()` or SQLite `PRAGMA` column checks.
- Initial revision `284294a37523_initial_v2_schema.py` creates all 14 indexed tables cleanly on both SQLite and PostgreSQL (`render_as_batch=True` enabled automatically for SQLite).

## 2. Step-by-Step Cutover Plan (When Approved)
1. **Provision Isolated Staging Neon Branch / Database:** Create a new Neon database branch or instance for V2 (`DATABASE_URL=postgresql://...?sslmode=require`).
2. **Apply V2 Schema:** Run `alembic upgrade head` inside `rebuild-v2/backend/` against the staging PostgreSQL database.
3. **Export/Transform V1 Academic Data (Read-Only):**
   - Extract `academic_terms`, `rooms`, `divisions`, `practical_groups` -> `batch_groups`, `faculty`, `subjects`, `teaching_requirements` -> `academic_loads`, and published `schedule_versions` / `scheduled_sessions` via a read-only ETL script.
   - Preserve `is_external=True` for `NONE` faculty.
   - Re-hash any migrated user accounts with Argon2id (forcing password reset on first login).
4. **Verify Parity:**
   - Run V2 `GET /api/v1/setup/loads/verify` and `GET /api/v1/timetable/versions/{id}/validate`.
   - Generate Master, Class, Lab, and Faculty Excel exports and compare against V1 reference outputs.
5. **Blue/Green Deployment:**
   - Deploy `rebuild-v2/backend` to a staging Render service and `rebuild-v2/frontend` to a staging Vercel preview before any DNS/production cutover.
