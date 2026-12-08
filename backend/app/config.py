"""Central path and environment configuration for the EV Pal backend."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = ROOT_DIR / "data"
OWNER_UPLOADS_DIR = DATA_DIR / "owner_uploads"
EV_MODELS_PATH = DATA_DIR / "ev_models.json"
TCO_ASSUMPTIONS_PATH = DATA_DIR / "tco_assumptions.json"
CHARGERS_PATH = DATA_DIR / "chargers_india.json"
ML_DIR = ROOT_DIR / "ml"
SOH_MODEL_PATH = ML_DIR / "soh_model.joblib"
SOH_TRAINING_DATA_PATH = ML_DIR / "soh_training_data.csv"
POLICY_CORPUS_DIR = DATA_DIR / "policy_corpus"
MANUALS_CORPUS_DIR = DATA_DIR / "manuals_corpus"
_DEV_JWT_SECRET_PATH = DATA_DIR / ".jwt_dev_secret"

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _as_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _as_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def _as_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _load_or_create_dev_jwt_secret() -> str:
    env_val = (os.getenv("JWT_SECRET_KEY") or "").strip()
    if env_val:
        return env_val
    try:
        if _DEV_JWT_SECRET_PATH.is_file():
            existing = _DEV_JWT_SECRET_PATH.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                return existing
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_urlsafe(48)
        _DEV_JWT_SECRET_PATH.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return secrets.token_urlsafe(48)


def _parse_cors_origins() -> tuple[str, ...]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173",
    )
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return tuple(items) or ("http://127.0.0.1:5173", "http://localhost:5173")


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. Values are read once during process startup."""

    database_url: str
    log_format: str
    log_level: str
    log_dir: Path
    gemini_api_key: str | None
    gemini_model: str
    gemini_fallback_model: str | None
    llm_timeout_s: float
    llm_max_retries: int
    google_maps_api_key: str | None = None
    openchargemap_api_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True
    jwt_secret_key: str = ""
    jwt_access_token_minutes: int = 30
    refresh_token_days: int = 14
    cookie_secure: bool = False
    cors_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")
    rate_limit_enabled: bool = True
    max_failed_login_attempts: int = 5
    account_lockout_minutes: int = 15
    allow_private_webhooks: bool = False

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def google_maps_configured(self) -> bool:
        return bool(self.google_maps_api_key)

    @property
    def openchargemap_configured(self) -> bool:
        return bool(self.openchargemap_api_key)

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and (self.smtp_from or self.smtp_user))

    @property
    def database_backend(self) -> str:
        lower = self.database_url.lower()
        if lower.startswith("postgresql") or lower.startswith("postgres"):
            return "postgresql"
        if lower.startswith("sqlite"):
            return "sqlite"
        return "other"


def get_settings() -> Settings:
    default_db = f"sqlite:///{(ROOT_DIR / 'ev_pal.db').as_posix()}"
    return Settings(
        database_url=os.getenv("DATABASE_URL", default_db),
        log_format=os.getenv("LOG_FORMAT", "console").lower(),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        log_dir=Path(os.getenv("LOG_DIR", str(BACKEND_DIR / "logs"))),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        # Callable on this project's Gemini key as verified on 2026-12-07.
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.6-flash") or None,
        llm_timeout_s=_as_float("LLM_TIMEOUT_S", 20.0, minimum=0.1),
        llm_max_retries=_as_int("LLM_MAX_RETRIES", 2, minimum=0),
        google_maps_api_key=os.getenv("GOOGLE_MAPS_API_KEY") or None,
        openchargemap_api_key=os.getenv("OPENCHARGEMAP_API_KEY") or None,
        smtp_host=os.getenv("SMTP_HOST") or None,
        smtp_port=_as_int("SMTP_PORT", 587, minimum=1),
        smtp_user=os.getenv("SMTP_USER") or None,
        smtp_password=os.getenv("SMTP_PASSWORD") or None,
        smtp_from=os.getenv("SMTP_FROM") or None,
        smtp_use_tls=_as_bool("SMTP_USE_TLS", True),
        jwt_secret_key=_load_or_create_dev_jwt_secret(),
        jwt_access_token_minutes=_as_int("JWT_ACCESS_TOKEN_MINUTES", 30, minimum=5),
        refresh_token_days=_as_int("REFRESH_TOKEN_DAYS", 14, minimum=1),
        cookie_secure=_as_bool("COOKIE_SECURE", False),
        cors_origins=_parse_cors_origins(),
        rate_limit_enabled=_as_bool("RATE_LIMIT_ENABLED", True),
        max_failed_login_attempts=_as_int("MAX_FAILED_LOGIN_ATTEMPTS", 5, minimum=3),
        account_lockout_minutes=_as_int("ACCOUNT_LOCKOUT_MINUTES", 15, minimum=1),
        allow_private_webhooks=_as_bool("ALLOW_PRIVATE_WEBHOOKS", False),
    )


settings = get_settings()
