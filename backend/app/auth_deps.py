"""FastAPI authentication dependencies and HttpOnly cookie helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import select

from app.config import settings
from app.db.database import get_session_factory
from app.db.models import User, UserRole, UserSession
from app.security import TokenError, decode_access_token, hash_token

REFRESH_COOKIE_NAME = "evpal_refresh_token"


@dataclass(frozen=True)
class AuthContext:
    user_id: int
    email: str
    role: str
    session_id: str | None


def get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _extract_bearer_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _resolve_from_bearer(token: str) -> AuthContext:
    try:
        payload = decode_access_token(token)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    user_id = int(payload["sub"])
    session_id = str(payload["sid"])
    now = datetime.now(timezone.utc)

    db = get_session_factory()()
    try:
        user_session = db.get(UserSession, session_id)
        if user_session is None or user_session.user_id != user_id or user_session.revoked_at is not None:
            raise HTTPException(status_code=401, detail="Session has been revoked. Please sign in again.")
        exp = _as_utc(user_session.expires_at)
        if exp is None or exp <= now:
            raise HTTPException(status_code=401, detail="Session has expired. Please sign in again.")
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise HTTPException(status_code=401, detail="Account is inactive or unavailable.")
        role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
        return AuthContext(user_id=user.id, email=user.email or "", role=role_val, session_id=session_id)
    finally:
        db.close()


def _resolve_from_refresh_cookie(request: Request) -> AuthContext | None:
    raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw:
        return None
    now = datetime.now(timezone.utc)
    db = get_session_factory()()
    try:
        row = db.scalar(select(UserSession).where(UserSession.refresh_token_hash == hash_token(raw)))
        if row is None or row.revoked_at is not None:
            return None
        exp = _as_utc(row.expires_at)
        if exp is None or exp <= now:
            return None
        user = db.get(User, row.user_id)
        if user is None or not user.is_active:
            return None
        role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
        return AuthContext(user_id=user.id, email=user.email or "", role=role_val, session_id=row.id)
    finally:
        db.close()


def get_current_auth(request: Request) -> AuthContext:
    """Strictly require a valid Bearer JWT backed by an active DB session."""
    token = _extract_bearer_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return _resolve_from_bearer(token)


def get_current_auth_or_cookie(request: Request) -> AuthContext:
    """Accept Bearer JWT OR active HttpOnly refresh cookie (for browser <img> / download links)."""
    token = _extract_bearer_token(request)
    if token:
        return _resolve_from_bearer(token)
    cookie_ctx = _resolve_from_refresh_cookie(request)
    if cookie_ctx is not None:
        return cookie_ctx
    raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")


def get_optional_auth(request: Request) -> AuthContext | None:
    """Return AuthContext if authenticated via Bearer token, otherwise None for guest access."""
    token = _extract_bearer_token(request)
    if not token:
        return None
    return _resolve_from_bearer(token)


def require_admin(request: Request) -> AuthContext:
    ctx = get_current_auth(request)
    if ctx.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=403, detail="Administrator privileges required.")
    return ctx
