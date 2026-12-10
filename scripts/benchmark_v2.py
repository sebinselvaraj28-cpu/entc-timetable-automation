"""Measure actual V2 API, CP-SAT solver, validation, heatmap, and Excel export latencies."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

tmp = tempfile.mkdtemp(prefix="entc_v2_bench_")
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tmp) / 'bench.db').as_posix()}"
os.environ["SECRET_KEY"] = "bench-secret-key-at-least-32-characters-long-123"
os.environ["INITIAL_ADMIN_PASSWORD"] = "BenchPass@2026"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed_service import seed_initial_data  # noqa: E402


def timed(fn):
    t0 = time.perf_counter()
    res = fn()
    return res, round((time.perf_counter() - t0) * 1000, 2)


def main() -> None:
    eng = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=eng)
    Sess = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    db = Sess()
    seed_initial_data(db)
    db.close()

    def override_db():
        s = Sess()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_db

    with TestClient(app) as client:
        r, ms = timed(lambda: client.get("/health"))
        print(f"GET /health: {r.status_code} | {ms} ms")

        r, ms = timed(lambda: client.post("/api/v1/auth/login", json={"username": "admin", "password": "BenchPass@2026"}))
        print(f"POST /api/v1/auth/login (Argon2id): {r.status_code} | {ms} ms")
        hdr = {"Authorization": f"Bearer {r.json()['access_token']}"}

        r, ms = timed(lambda: client.post("/api/v1/timetable/generate", headers=hdr, json={"term_id": 1, "name": "Bench"}))
        vid = r.json()["version"]["id"]
        print(f"POST /api/v1/timetable/generate: {r.status_code} | {ms} ms | solve_time_ms={r.json()['stats']['solve_time_ms']}")

        endpoints = [
            f"/api/v1/timetable/versions/{vid}/sessions",
            f"/api/v1/timetable/versions/{vid}/validate",
            f"/api/v1/timetable/versions/{vid}/heatmaps/classrooms",
            f"/api/v1/timetable/versions/{vid}/heatmaps/labs",
            f"/api/v1/export/versions/{vid}/classes?mode=class-consolidated",
            f"/api/v1/export/versions/{vid}/labs?mode=lab-consolidated",
            f"/api/v1/export/versions/{vid}/faculty?mode=faculty-consolidated",
        ]
        for ep in endpoints:
            r, ms = timed(lambda ep=ep: client.get(ep, headers=hdr))
            print(f"GET {ep}: {r.status_code} | {ms} ms | {len(r.content)} bytes")


if __name__ == "__main__":
    main()
