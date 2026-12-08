"""Authentication, session management, and security audit API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth_deps import (
    REFRESH_COOKIE_NAME,
    AuthContext,
    clear_refresh_cookie,
    get_client_ip,
    get_current_auth,
    set_refresh_cookie,
)
from app.db.database import get_session_factory
from app.db.models import User
from app.models.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    ClaimLocalDataResponse,
    LoginRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    SecurityEventOut,
    SessionOut,
    SignupRequest,
    UserOut,
)
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter()


def _raise_auth_http(exc: AuthError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/signup", response_model=AuthTokenResponse, status_code=201)
def signup(req: SignupRequest, request: Request, response: Response):
    session = get_session_factory()()
    try:
        payload, raw_refresh = auth_service.signup_user(
            session,
            email=req.email,
            password=req.password,
            full_name=req.full_name,
            phone=req.phone,
            city=req.city,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        set_refresh_cookie(response, raw_refresh)
        return payload
    except AuthError as exc:
        _raise_auth_http(exc)
    finally:
        session.close()


@router.post("/login", response_model=AuthTokenResponse)
def login(req: LoginRequest, request: Request, response: Response):
    session = get_session_factory()()
    try:
        payload, raw_refresh = auth_service.login_user(
            session,
            email=req.email,
            password=req.password,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        set_refresh_cookie(response, raw_refresh)
        return payload
    except AuthError as exc:
        _raise_auth_http(exc)
    finally:
        session.close()


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_token(
    request: Request,
    response: Response,
    req: RefreshRequest | None = None,
):
    raw_refresh = (req.refresh_token if req else None) or request.cookies.get(REFRESH_COOKIE_NAME) or ""
    session = get_session_factory()()
    try:
        payload, new_refresh = auth_service.refresh_session(
            session,
            raw_refresh_token=raw_refresh,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        set_refresh_cookie(response, new_refresh)
        return payload
    except AuthError as exc:
        clear_refresh_cookie(response)
        _raise_auth_http(exc)
    finally:
        session.close()


@router.post("/logout")
def logout(request: Request, response: Response):
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    session_id: str | None = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        from app.security import TokenError, decode_access_token
        try:
            claims = decode_access_token(auth_header[7:].strip())
            session_id = str(claims.get("sid") or "") or None
        except TokenError:
            session_id = None

    session = get_session_factory()()
    try:
        revoked = auth_service.logout_session(
            session,
            session_id=session_id,
            raw_refresh_token=raw_refresh,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        clear_refresh_cookie(response)
        return {"logged_out": True, "session_revoked": revoked}
    finally:
        session.close()


@router.post("/logout-all")
def logout_all(
    request: Request,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        count = auth_service.logout_all_sessions(
            session,
            user_id=auth.user_id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        clear_refresh_cookie(response)
        return {"logged_out_all": True, "revoked_sessions": count}
    finally:
        session.close()


@router.get("/me", response_model=UserOut)
def get_me(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        user = session.get(User, auth.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return auth_service.serialize_user(session, user)
    finally:
        session.close()


@router.patch("/me", response_model=UserOut)
def update_me(
    req: ProfileUpdateRequest,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        user = session.get(User, auth.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return auth_service.update_profile(
            session,
            user=user,
            full_name=req.full_name,
            phone=req.phone,
            city=req.city,
        )
    finally:
        session.close()


@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        user = session.get(User, auth.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        revoked = auth_service.change_password(
            session,
            user=user,
            current_password=req.current_password,
            new_password=req.new_password,
            current_session_id=auth.session_id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        return {"password_changed": True, "other_sessions_revoked": revoked}
    except AuthError as exc:
        _raise_auth_http(exc)
    finally:
        session.close()


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return auth_service.list_user_sessions(
            session,
            user_id=auth.user_id,
            current_session_id=auth.session_id,
        )
    finally:
        session.close()


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        ok = auth_service.revoke_session_by_id(
            session,
            user_id=auth.user_id,
            session_id=session_id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
        if not ok:
            raise HTTPException(status_code=404, detail="Session not found")
        return {"revoked": True, "session_id": session_id}
    finally:
        session.close()


@router.get("/security-events", response_model=list[SecurityEventOut])
def get_security_events(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return auth_service.list_security_events(session, user_id=auth.user_id, limit=30)
    finally:
        session.close()


@router.post("/claim-local-data", response_model=ClaimLocalDataResponse)
def claim_local_data(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return auth_service.claim_unowned_local_data(session, user_id=auth.user_id)
    finally:
        session.close()
