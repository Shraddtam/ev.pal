"""Authentication, session management, lockout, and security audit service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import OwnerVehicle, SavedScenario, SecurityEvent, User, UserRole, UserSession
from app.observability import log_event, request_id_ctx
from app.security import (
    create_access_token,
    generate_refresh_token,
    hash_email,
    hash_password,
    hash_token,
    normalize_email,
    validate_password_strength,
    verify_dummy_password,
    verify_password,
)


class AuthError(Exception):
    def __init__(self, message: str, *, status_code: int = 401, error_code: str = "AUTH_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def record_security_event(
    session: Session,
    *,
    event_type: str,
    user_id: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = True,
) -> SecurityEvent:
    row = SecurityEvent(
        user_id=user_id,
        event_type=event_type,
        ip_address=(ip_address or "")[:64] or None,
        user_agent=(user_agent or "")[:512] or None,
        request_id=request_id_ctx.get(),
        details_json=details,
    )
    session.add(row)
    if commit:
        session.commit()
    log_event(
        "audit",
        f"security_{event_type}",
        user_id=user_id,
        ip_address=ip_address,
        details=details,
    )
    return row


def serialize_user(session: Session, user: User) -> dict[str, Any]:
    now = _utcnow()
    active_sessions = (
        session.scalar(
            select(func.count(UserSession.id)).where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
        )
        or 0
    )
    unowned_vehicles = (
        session.scalar(select(func.count(OwnerVehicle.id)).where(OwnerVehicle.user_id.is_(None))) or 0
    )
    unowned_scenarios = (
        session.scalar(select(func.count(SavedScenario.id)).where(SavedScenario.user_id.is_(None))) or 0
    )
    return {
        "id": user.id,
        "email": user.email or "",
        "full_name": user.full_name,
        "phone": user.phone,
        "city": user.city,
        "role": user.role.value if hasattr(user.role, "value") else str(user.role),
        "is_active": user.is_active,
        "email_verified": user.email_verified,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
        "active_sessions_count": int(active_sessions),
        "unowned_local_vehicles": int(unowned_vehicles),
        "unowned_local_scenarios": int(unowned_scenarios),
    }


def _issue_session_tokens(
    session: Session,
    user: User,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], str]:
    now = _utcnow()
    raw_refresh = generate_refresh_token()
    sid = str(uuid.uuid4())
    user_session = UserSession(
        id=sid,
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        ip_address=(ip_address or "")[:64] or None,
        user_agent=(user_agent or "")[:512] or None,
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(days=settings.refresh_token_days),
    )
    session.add(user_session)
    session.flush()

    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    access_token, expires_in = create_access_token(
        user_id=user.id,
        email=user.email or "",
        role=role_val,
        session_id=sid,
    )
    return (
        {
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in_seconds": expires_in,
            "session_id": sid,
            "user": serialize_user(session, user),
        },
        raw_refresh,
    )


def signup_user(
    session: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    phone: str | None = None,
    city: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], str]:
    try:
        clean_email = normalize_email(email)
        validate_password_strength(password)
    except ValueError as exc:
        raise AuthError(str(exc), status_code=422, error_code="VALIDATION_ERROR") from exc

    existing = session.scalar(select(User).where(User.email == clean_email))
    if existing is not None:
        raise AuthError(
            "An account with this email already exists. Please sign in instead.",
            status_code=409,
            error_code="EMAIL_EXISTS",
        )

    now = _utcnow()
    user = User(
        email=clean_email,
        email_hash=hash_email(clean_email),
        full_name=full_name.strip(),
        phone=(phone or "").strip() or None,
        city=(city or "").strip() or None,
        password_hash=hash_password(password),
        role=UserRole.USER,
        is_active=True,
        email_verified=False,
        failed_login_attempts=0,
        last_login_at=now,
    )
    session.add(user)
    session.flush()

    auth_payload, raw_refresh = _issue_session_tokens(
        session,
        user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    record_security_event(
        session,
        event_type="signup",
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"email_hash": user.email_hash},
        commit=False,
    )
    session.commit()
    auth_payload["user"] = serialize_user(session, user)
    return auth_payload, raw_refresh


def login_user(
    session: Session,
    *,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], str]:
    try:
        clean_email = normalize_email(email)
    except ValueError:
        verify_dummy_password(password)
        raise AuthError("Invalid email or password.", status_code=401, error_code="INVALID_CREDENTIALS")

    user = session.scalar(select(User).where(User.email == clean_email))
    if user is None or not user.password_hash:
        verify_dummy_password(password)
        record_security_event(
            session,
            event_type="login_failed",
            user_id=None,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": "unknown_account"},
        )
        raise AuthError("Invalid email or password.", status_code=401, error_code="INVALID_CREDENTIALS")

    if not user.is_active:
        record_security_event(
            session,
            event_type="login_blocked_inactive",
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        raise AuthError("This account has been deactivated.", status_code=403, error_code="ACCOUNT_INACTIVE")

    now = _utcnow()
    locked_until = _as_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        mins_left = max(1, int((locked_until - now).total_seconds() // 60) + 1)
        record_security_event(
            session,
            event_type="login_blocked_locked",
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"minutes_remaining": mins_left},
        )
        raise AuthError(
            f"Account temporarily locked after repeated failed attempts. Try again in ~{mins_left} minute(s).",
            status_code=423,
            error_code="ACCOUNT_LOCKED",
        )

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.max_failed_login_attempts:
            user.locked_until = now + timedelta(minutes=settings.account_lockout_minutes)
            record_security_event(
                session,
                event_type="account_locked",
                user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"failed_attempts": user.failed_login_attempts},
                commit=False,
            )
            session.commit()
            raise AuthError(
                f"Too many failed logins. Account locked for {settings.account_lockout_minutes} minutes.",
                status_code=423,
                error_code="ACCOUNT_LOCKED",
            )
        record_security_event(
            session,
            event_type="login_failed",
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"failed_attempts": user.failed_login_attempts},
            commit=False,
        )
        session.commit()
        raise AuthError("Invalid email or password.", status_code=401, error_code="INVALID_CREDENTIALS")

    # Successful authentication — reset lockout counter & issue fresh tokens
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    auth_payload, raw_refresh = _issue_session_tokens(
        session,
        user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    record_security_event(
        session,
        event_type="login_success",
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"session_id": auth_payload["session_id"]},
        commit=False,
    )
    session.commit()
    auth_payload["user"] = serialize_user(session, user)
    return auth_payload, raw_refresh


def refresh_session(
    session: Session,
    *,
    raw_refresh_token: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], str]:
    if not raw_refresh_token:
        raise AuthError("Refresh token is missing.", status_code=401, error_code="REFRESH_MISSING")

    token_hash = hash_token(raw_refresh_token)
    user_session = session.scalar(
        select(UserSession).where(UserSession.refresh_token_hash == token_hash)
    )
    if user_session is None:
        raise AuthError("Invalid or expired session.", status_code=401, error_code="INVALID_REFRESH")

    now = _utcnow()
    # Reuse detection: if an already-revoked refresh token is replayed, revoke ALL active sessions for that user!
    if user_session.revoked_at is not None:
        active_rows = session.scalars(
            select(UserSession).where(
                UserSession.user_id == user_session.user_id,
                UserSession.revoked_at.is_(None),
            )
        ).all()
        for row in active_rows:
            row.revoked_at = now
        record_security_event(
            session,
            event_type="refresh_token_reuse_detected",
            user_id=user_session.user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reused_session_id": user_session.id, "revoked_count": len(active_rows)},
            commit=False,
        )
        session.commit()
        raise AuthError(
            "Session token reuse detected. All sessions were revoked for your safety; please sign in again.",
            status_code=401,
            error_code="TOKEN_REUSE_DETECTED",
        )

    expires_at = _as_utc(user_session.expires_at)
    if expires_at is None or expires_at <= now:
        user_session.revoked_at = now
        session.commit()
        raise AuthError("Session has expired. Please sign in again.", status_code=401, error_code="SESSION_EXPIRED")

    user = session.get(User, user_session.user_id)
    if user is None or not user.is_active:
        user_session.revoked_at = now
        session.commit()
        raise AuthError("Account is unavailable.", status_code=401, error_code="ACCOUNT_INACTIVE")

    # Rotate refresh token (revoke old session row, issue new session row)
    user_session.revoked_at = now
    auth_payload, new_refresh = _issue_session_tokens(
        session,
        user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    record_security_event(
        session,
        event_type="token_refreshed",
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"old_session_id": user_session.id, "new_session_id": auth_payload["session_id"]},
        commit=False,
    )
    session.commit()
    auth_payload["user"] = serialize_user(session, user)
    return auth_payload, new_refresh


def logout_session(
    session: Session,
    *,
    session_id: str | None = None,
    raw_refresh_token: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    row: UserSession | None = None
    if session_id:
        row = session.get(UserSession, session_id)
    if row is None and raw_refresh_token:
        row = session.scalar(
            select(UserSession).where(UserSession.refresh_token_hash == hash_token(raw_refresh_token))
        )
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = _utcnow()
        record_security_event(
            session,
            event_type="logout",
            user_id=row.user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"session_id": row.id},
            commit=False,
        )
        session.commit()
    return True


def logout_all_sessions(
    session: Session,
    *,
    user_id: int,
    except_session_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> int:
    now = _utcnow()
    stmt = select(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    )
    if except_session_id:
        stmt = stmt.where(UserSession.id != except_session_id)
    rows = session.scalars(stmt).all()
    for row in rows:
        row.revoked_at = now
    record_security_event(
        session,
        event_type="logout_all",
        user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"revoked_count": len(rows), "kept_current": bool(except_session_id)},
        commit=False,
    )
    session.commit()
    return len(rows)


def list_user_sessions(session: Session, *, user_id: int, current_session_id: str | None = None) -> list[dict[str, Any]]:
    now = _utcnow()
    rows = session.scalars(
        select(UserSession)
        .where(UserSession.user_id == user_id)
        .order_by(UserSession.created_at.desc())
        .limit(20)
    ).all()
    results = []
    for row in rows:
        exp = _as_utc(row.expires_at)
        is_active = row.revoked_at is None and (exp is not None and exp > now)
        results.append(
            {
                "id": row.id,
                "user_agent": row.user_agent,
                "ip_address": row.ip_address,
                "created_at": row.created_at,
                "last_used_at": row.last_used_at,
                "expires_at": row.expires_at,
                "revoked_at": row.revoked_at,
                "is_current": bool(current_session_id and row.id == current_session_id),
                "is_active": is_active,
            }
        )
    return results


def revoke_session_by_id(
    session: Session,
    *,
    user_id: int,
    session_id: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    row = session.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id)
    )
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = _utcnow()
        record_security_event(
            session,
            event_type="session_revoked",
            user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"session_id": session_id},
            commit=False,
        )
        session.commit()
    return True


def update_profile(
    session: Session,
    *,
    user: User,
    full_name: str | None = None,
    phone: str | None = None,
    city: str | None = None,
) -> dict[str, Any]:
    if full_name is not None:
        user.full_name = full_name.strip()
    if phone is not None:
        user.phone = phone.strip() or None
    if city is not None:
        user.city = city.strip() or None
    session.add(user)
    session.commit()
    session.refresh(user)
    return serialize_user(session, user)


def change_password(
    session: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
    current_session_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> int:
    if not verify_password(current_password, user.password_hash):
        record_security_event(
            session,
            event_type="password_change_failed",
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        raise AuthError("Current password is incorrect.", status_code=401, error_code="INVALID_PASSWORD")
    try:
        validate_password_strength(new_password)
    except ValueError as exc:
        raise AuthError(str(exc), status_code=422, error_code="WEAK_PASSWORD") from exc
    if verify_password(new_password, user.password_hash):
        raise AuthError("New password must be different from your current password.", status_code=422, error_code="SAME_PASSWORD")

    user.password_hash = hash_password(new_password)
    session.add(user)
    revoked_others = logout_all_sessions(
        session,
        user_id=user.id,
        except_session_id=current_session_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    record_security_event(
        session,
        event_type="password_changed",
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"other_sessions_revoked": revoked_others},
    )
    return revoked_others


def list_security_events(session: Session, *, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(SecurityEvent)
        .where(SecurityEvent.user_id == user_id)
        .order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "ip_address": r.ip_address,
            "user_agent": r.user_agent,
            "request_id": r.request_id,
            "details": r.details_json,
            "created_at": r.created_at,
        }
        for r in rows
    ]


def claim_unowned_local_data(session: Session, *, user_id: int) -> dict[str, int]:
    """Attach legacy guest records (`user_id IS NULL`) to the newly authenticated user."""
    vehicles = session.scalars(select(OwnerVehicle).where(OwnerVehicle.user_id.is_(None))).all()
    scenarios = session.scalars(select(SavedScenario).where(SavedScenario.user_id.is_(None))).all()
    for v in vehicles:
        v.user_id = user_id
    for s in scenarios:
        s.user_id = user_id
    if vehicles or scenarios:
        record_security_event(
            session,
            event_type="local_data_claimed",
            user_id=user_id,
            details={"vehicles": len(vehicles), "scenarios": len(scenarios)},
            commit=False,
        )
        session.commit()
    return {"claimed_vehicles": len(vehicles), "claimed_scenarios": len(scenarios)}
