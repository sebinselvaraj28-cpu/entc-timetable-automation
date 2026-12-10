"""Application settings with strict secret validation and isolated V2 defaults."""
from __future__ import annotations

import re
import secrets
from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ENVIRONMENT: str = "development"
    APP_NAME: str = "ENTC Timetable Automation V2"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'timetable_v2.db').as_posix()}"

    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    FRONTEND_URL: str = "http://localhost:3000,http://127.0.0.1:3000"
    MAX_UPLOAD_MB: int = 10
    SOLVER_MAX_TIME_SECONDS: float = 20.0

    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    EXPORT_DIR: Path = BASE_DIR / "exports"

    @field_validator("SECRET_KEY", mode="before")
    @classmethod
    def _validate_secret_key(cls, value: str | None, info) -> str:
        env = (info.data.get("ENVIRONMENT") or "development").lower()
        cleaned = (value or "").strip()
        if not cleaned:
            if env == "production":
                raise ValueError("SECRET_KEY must be set in production environment")
            return _EPHEMERAL_DEV_SECRET
        if env == "production" and len(cleaned) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters in production")
        return cleaned

    @property
    def cors_origins(self) -> list[str]:
        origins = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://entc-timetable-automation.vercel.app",
        ]
        for raw in (self.FRONTEND_URL or "").split(","):
            val = raw.strip().strip("\"'")
            md_match = re.search(r"\[[^\]]*\]\((https?://[^)\s]+)\)", val)
            cleaned = (md_match.group(1) if md_match else val).rstrip("/")
            if cleaned and cleaned not in origins:
                origins.append(cleaned)
        return origins

    @property
    def max_upload_bytes(self) -> int:
        return max(1, self.MAX_UPLOAD_MB) * 1024 * 1024


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
