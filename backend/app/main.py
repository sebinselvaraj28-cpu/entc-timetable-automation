"""FastAPI application entrypoint with CORS, startup DB/seed check, and v1 routers."""
import os
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.academics import router as academics_router
from app.api.v1.auth import router as auth_router
from app.api.v1.curriculum import router as curriculum_router
from app.api.v1.loadsheet import router as loadsheet_router
from app.api.v1.timetable import router as timetable_router
from app.core.config import settings
from app.seed.init_db import init_database

os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.EXPORT_DIR, exist_ok=True)


def _get_cors_origins() -> list[str]:
    origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://entc-timetable-automation.vercel.app",
    ]
    frontend_url = os.getenv("FRONTEND_URL", "")
    if frontend_url:
        for raw_origin in frontend_url.split(","):
            val = raw_origin.strip().strip("\"'")
            md_match = re.search(r"\[[^\]]*\]\((https?://[^)\s]+)\)", val)
            cleaned = (md_match.group(1) if md_match else val).rstrip("/")
            if cleaned and cleaned not in origins:
                origins.append(cleaned)
    return origins


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_origin_regex=r"https://entc-timetable-automation.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(loadsheet_router, prefix=settings.API_V1_PREFIX)
app.include_router(academics_router, prefix=settings.API_V1_PREFIX)
app.include_router(curriculum_router, prefix=settings.API_V1_PREFIX)
app.include_router(timetable_router, prefix=settings.API_V1_PREFIX)
