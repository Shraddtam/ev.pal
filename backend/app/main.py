"""FastAPI entry point for the EV Pal platform."""

from __future__ import annotations

import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.auth_deps import get_client_ip
from app.config import settings
from app.db.database import database_is_reachable, init_database
from app.db.seed import seed_database
from app.errors import AppError
from app.metrics import metrics
from app.observability import configure_logging, log_event, request_id_ctx
from app.routes import (
    agent,
    auth,
    chargers,
    chat,
    ev_models,
    owner_vehicle,
    policy,
    range as range_route,
    recommend,
    scenarios,
    soh,
    tco,
)
from app.security import rate_limiter
from app.services import soh_estimator
from app.services.llm_client import get_llm_client

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,128}$")

# Per-IP sliding-window rate limits (requests per 60-second window)
_AUTH_RATE_LIMIT = 25
_LLM_RATE_LIMIT = 35
_GENERAL_RATE_LIMIT = 300


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging(settings)
    try:
        init_database()
        from app.db.database import get_session_factory
        session = get_session_factory()()
        try:
            seed_database(session)
        finally:
            session.close()
        log_event(
            "app",
            "database_seeded",
            database_ready=True,
            database_backend=settings.database_backend,
        )
    except Exception:
        log_event("error", "database_initialization_failed", level=40, exc_info=True)
    yield
    log_event("app", "shutdown")


app = FastAPI(
    title="EV Pal API",
    description="Integrated EV decision-support platform for the Indian EV market.",
    version="0.3.0",
    lifespan=lifespan,
)

# Strict CORS allowlist (never combine wildcard '*' with allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Content-Disposition"],
)


def _apply_security_headers(request: Request, response) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
    if request.url.path.startswith("/auth"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    if not request.url.path.endswith("/export"):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")


def _check_rate_limit(request: Request) -> tuple[bool, int]:
    if not settings.rate_limit_enabled or request.method == "OPTIONS":
        return True, 0
    path = request.url.path
    if path in {"/health", "/ready"}:
        return True, 0
    client_ip = get_client_ip(request) or "unknown"
    if path.startswith("/auth/login") or path.startswith("/auth/signup") or path.startswith("/auth/refresh"):
        return rate_limiter.check(f"auth:{client_ip}", limit=_AUTH_RATE_LIMIT, window_seconds=60)
    if path.startswith("/agent/query") or path.startswith("/chat/explain"):
        return rate_limiter.check(f"llm:{client_ip}", limit=_LLM_RATE_LIMIT, window_seconds=60)
    return rate_limiter.check(f"api:{client_ip}", limit=_GENERAL_RATE_LIMIT, window_seconds=60)


@app.middleware("http")
async def request_observability_and_security(request: Request, call_next):
    incoming = request.headers.get("X-Request-ID", "")
    request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else str(uuid.uuid4())
    token = request_id_ctx.set(request_id)
    started = time.perf_counter()
    response = None
    try:
        allowed, retry_after = _check_rate_limit(request)
        if not allowed:
            log_event(
                "audit",
                "rate_limited",
                level=30,
                path=request.url.path,
                ip_address=get_client_ip(request),
                retry_after=retry_after,
            )
            response = JSONResponse(
                status_code=429,
                content=_error_payload("RATE_LIMITED", f"Too many requests. Please retry in {retry_after}s."),
                headers={"Retry-After": str(retry_after)},
            )
            _apply_security_headers(request, response)
            return response

        response = await call_next(request)
        _apply_security_headers(request, response)
        return response
    finally:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        status_code = response.status_code if response is not None else 500
        metrics.record_request(latency_ms=latency_ms, status_code=status_code)
        log_event(
            "access",
            "request_complete",
            method=request.method,
            path=request.url.path,
            status_code=status_code,
            latency_ms=latency_ms,
        )
        if response is not None:
            response.headers["X-Request-ID"] = request_id
        request_id_ctx.reset(token)


def _error_payload(error_code: str, message: str) -> dict:
    return {"error_code": error_code, "message": message, "request_id": request_id_ctx.get()}


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError):
    log_event("error", "application_error", level=40, error_code=exc.error_code, message=exc.message)
    return JSONResponse(status_code=exc.status_code, content=_error_payload(exc.error_code, exc.message))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError):
    log_event("error", "validation_error", level=40, error_code="VALIDATION_ERROR", error_count=len(exc.errors()))
    return JSONResponse(
        status_code=422,
        content=_error_payload("VALIDATION_ERROR", "Request validation failed.") | {"details": exc.errors()},
    )


@app.exception_handler(HTTPException)
async def http_error_handler(_request: Request, exc: HTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request could not be completed."
    return JSONResponse(status_code=exc.status_code, content=_error_payload("HTTP_ERROR", message))


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception):
    log_event("error", "unhandled_exception", level=40, error_code="INTERNAL_ERROR", exc_info=True)
    return JSONResponse(status_code=500, content=_error_payload("INTERNAL_ERROR", "An unexpected server error occurred."))


@app.get("/health", tags=["meta"])
def health_check():
    return {
        "status": "ok",
        "service": "ev-pal-backend",
        "database_backend": settings.database_backend,
    }


@app.get("/ready", tags=["meta"])
def ready_check():
    result = {
        "database": database_is_reachable(),
        "database_backend": settings.database_backend,
        "soh_model": False,
        "gemini": {
            "configured": settings.gemini_configured,
            "model": settings.gemini_model,
            "model_ok": False,
        },
    }
    try:
        soh_estimator._load_model()
        result["soh_model"] = True
    except Exception:
        pass
    if settings.gemini_configured:
        try:
            result["gemini"]["model_ok"] = get_llm_client().health_check()
        except AppError as exc:
            result["gemini"]["error_code"] = exc.error_code
    result["ready"] = result["database"] and result["soh_model"]
    return result


@app.get("/metrics", tags=["meta"])
def metric_snapshot():
    return metrics.snapshot()


app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(ev_models.router, prefix="/ev-models", tags=["ev-models"])
app.include_router(tco.router, prefix="/tco", tags=["tco"])
app.include_router(soh.router, prefix="/soh", tags=["soh"])
app.include_router(policy.router, prefix="/policy", tags=["policy"])
app.include_router(recommend.router, prefix="/recommend", tags=["recommend"])
app.include_router(range_route.router, prefix="/range", tags=["range"])
app.include_router(scenarios.router, prefix="/scenarios", tags=["scenarios"])
app.include_router(chargers.router, prefix="/chargers", tags=["chargers"])
app.include_router(owner_vehicle.router, prefix="/my-vehicle", tags=["my-vehicle"])
app.include_router(agent.router, prefix="/agent", tags=["agent"])
app.include_router(chat.router, prefix="/chat", tags=["chat"])
