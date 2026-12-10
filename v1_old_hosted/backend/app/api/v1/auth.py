"""Authentication and user session endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, oauth2_scheme, revoke_token, verify_password
from app.models.system import AuditLog, User
from app.schemas import LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if user.role != "ADMIN" or not user.active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access only: non-admin accounts are disabled.",
        )
    token = create_access_token(subject=user.username, role=user.role)
    return TokenResponse(
        access_token=token,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        faculty_id=user.faculty_id,
    )


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "faculty_id": current_user.faculty_id,
    }


@router.post("/logout")
def logout(
    token: str | None = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Explicitly end authenticated session and revoke the current Bearer token."""
    if token:
        revoke_token(token)
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="USER_LOGOUT",
            entity_type="User",
            entity_id=current_user.username,
        )
    )
    db.commit()
    return {"status": "signed_out", "username": current_user.username}
