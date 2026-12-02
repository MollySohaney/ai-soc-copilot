"""Purpose: Expose local login, logout, and current-session endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies.auth import require_authenticated_user
from api.dependencies.limits import require_login_abuse_control, require_public_abuse_control
from api.schemas.auth import LoginRequest, LoginResponse, UserRead
from backend.security.auth import (
    AuthenticatedPrincipal,
    authenticate_user,
    issue_session,
    revoke_session,
)
from backend.security.login_limiter import LoginAttemptLimiter, get_login_limiter
from backend.audit import AuditService
from config.settings import AppConfig, load_config
from db.models import RoleEnum, User
from db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])
PUBLIC_DEMO_USERNAME = "demo-visitor"


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(require_login_abuse_control)],
)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    config: AppConfig = Depends(load_config),
    limiter: LoginAttemptLimiter = Depends(get_login_limiter),
) -> LoginResponse:
    """Authenticate a local user and issue one revocable opaque session."""
    client_host = request.client.host if request.client is not None else "unknown"
    limit_key = limiter.key(client_host=client_host, username=payload.username)
    if not limiter.is_allowed(
        limit_key,
        max_attempts=config.auth_login_max_attempts,
        window_seconds=config.auth_login_window_seconds,
    ):
        AuditService(db).record(
            action="auth.login",
            outcome="denied",
            actor_identifier=payload.username,
            details={"reason": "rate_limited"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(config.auth_login_window_seconds)},
        )

    user = authenticate_user(
        db, username=payload.username, password=payload.password.get_secret_value()
    )
    if user is None:
        limiter.record_failure(limit_key, window_seconds=config.auth_login_window_seconds)
        AuditService(db).record(
            action="auth.login",
            outcome="failed",
            actor_identifier=payload.username,
            details={"reason": "invalid_credentials"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    limiter.clear(limit_key)
    issued = issue_session(db, user=user, config=config)
    AuditService(db).record(
        action="auth.login",
        outcome="succeeded",
        actor=user,
        target_type="auth_session",
        target_id=issued.session.id,
    )
    db.commit()
    return LoginResponse(
        access_token=issued.access_token,
        expires_at=issued.session.absolute_expires_at,
        user=UserRead.model_validate(user),
    )


@router.post(
    "/demo-session",
    response_model=LoginResponse,
    dependencies=[Depends(require_public_abuse_control("demo_session"))],
)
def create_demo_session(
    db: Session = Depends(get_db),
    config: AppConfig = Depends(load_config),
) -> LoginResponse:
    """Issue a read-only visitor session for the pre-provisioned demo identity."""
    if not config.public_demo_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

    user = db.scalar(select(User).where(User.username == PUBLIC_DEMO_USERNAME))
    if user is None or not user.is_active or user.role != RoleEnum.VIEWER:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The visitor demo is not initialized. Run `make setup` and try again.",
        )

    issued = issue_session(db, user=user, config=config)
    AuditService(db).record(
        action="auth.demo_session",
        outcome="succeeded",
        actor=user,
        target_type="auth_session",
        target_id=issued.session.id,
    )
    db.commit()
    return LoginResponse(
        access_token=issued.access_token,
        expires_at=issued.session.absolute_expires_at,
        user=UserRead.model_validate(user),
    )


@router.get("/me", response_model=UserRead)
def current_user(
    principal: AuthenticatedPrincipal = Depends(require_authenticated_user),
) -> UserRead:
    """Return safe identity fields for a valid session."""
    return UserRead.model_validate(principal.user)


@router.post("/logout", status_code=204)
def logout(
    principal: AuthenticatedPrincipal = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> None:
    """Revoke the caller's current session."""
    revoke_session(db, session=principal.session, commit=False)
    AuditService(db).record(
        action="auth.logout",
        outcome="succeeded",
        actor=principal.user,
        target_type="auth_session",
        target_id=principal.session.id,
    )
    db.commit()
