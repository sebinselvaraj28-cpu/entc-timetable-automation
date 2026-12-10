"""Authentication routes with Argon2id, rate limiting, refresh, and DB-backed revocation."""
from __future__ import annotations

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_token,
    decode_token,
    login_rate_limiter,
    verify_password,
)
from app.models.system import AuditLog, RevokedToken, User
from app.schemas.auth import LoginRequest, RefreshRequest, TokenResponse, UserProfile

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2_optional = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{payload.username.lower()}"
    if not login_rate_limiter.is_allowed(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait a minute and try again.",
        )

    user = db.query(User).filter(User.username == payload.username.strip(), User.active.is_(True)).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    login_rate_limiter.reset(rate_key)
    access_token, _, _ = create_token(subject=user.username, role=user.role, token_type="access")
    refresh_token, _, _ = create_token(subject=user.username, role=user.role, token_type="refresh")

    db.add(
        AuditLog(
            actor_username=user.username,
            action="LOGIN",
            entity_type="user",
            entity_id=str(user.id),
        )
    )
    db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserProfile(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=user.role,
            active=user.active,
        ),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        decoded = decode_token(payload.refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token") from exc

    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")

    jti = decoded.get("jti")
    username = decoded.get("sub")
    if not jti or not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    if db.query(RevokedToken).filter(RevokedToken.jti == jti).first() is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked")

    user = db.query(User).filter(User.username == username, User.active.is_(True)).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not active")

    # Rotate refresh token: revoke old refresh jti
    exp_ts = decoded.get("exp")
    if exp_ts:
        db.add(RevokedToken(jti=jti, expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc)))
        db.commit()

    new_access, _, _ = create_token(subject=user.username, role=user.role, token_type="access")
    new_refresh, _, _ = create_token(subject=user.username, role=user.role, token_type="refresh")
    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        expires_in_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserProfile(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=user.role,
            active=user.active,
        ),
    )


@router.post("/logout")
def logout(
    token: str | None = Depends(oauth2_optional),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if token:
        try:
            decoded = decode_token(token)
            jti = decoded.get("jti")
            exp_ts = decoded.get("exp")
            if jti and exp_ts and db.query(RevokedToken).filter(RevokedToken.jti == jti).first() is None:
                db.add(RevokedToken(jti=jti, expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc)))
                db.commit()
        except jwt.PyJWTError:
            pass
    return {"status": "logged_out", "username": current_user.username}


@router.get("/me", response_model=UserProfile)
def me(current_user: User = Depends(get_current_user)) -> UserProfile:
    return UserProfile(
        id=current_user.id,
        username=current_user.username,
        full_name=current_user.full_name,
        role=current_user.role,
        active=current_user.active,
    )
