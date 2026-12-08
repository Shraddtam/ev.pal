"""Request-scoped, redacted application logging.

The implementation deliberately uses the standard library so the logging
surface stays small and works in a local SQLite MVP as well as production.
"""

import json
import logging
import re
import sys
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from app.config import Settings

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(api[_-]?key|token|authorization|password)\s*([=:])\s*([^\s,;]+)"),
    re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s-]?)?\d{10}(?!\w)"),
)


def redact(value: Any) -> Any:
    """Mask keys, tokens, email addresses and phone-like strings recursively."""
    if isinstance(value, dict):
        return {str(key): redact("***REDACTED***" if _looks_secret_key(str(key)) else item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if not isinstance(value, str):
        return value
    redacted = value
    redacted = _SECRET_PATTERNS[0].sub("***REDACTED***", redacted)
    redacted = _SECRET_PATTERNS[1].sub(lambda match: f"{match.group(1)}{match.group(2)}***REDACTED***", redacted)
    redacted = _SECRET_PATTERNS[2].sub("***EMAIL***", redacted)
    return _SECRET_PATTERNS[3].sub("***PHONE***", redacted)


def _looks_secret_key(key: str) -> bool:
    # LLM usage metadata is operational telemetry, not an authentication token.
    if key.lower() in {"input_tokens", "output_tokens"}:
        return False
    return any(part in key.lower() for part in ("key", "token", "secret", "password", "authorization", "email", "phone"))


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        if isinstance(record.msg, (dict, list, tuple)):
            record.msg = json.dumps(redact(record.msg), default=str)
            record.args = ()
        else:
            record.msg = redact(str(record.msg))
            if record.args:
                record.args = tuple(redact(arg) for arg in record.args)
        if hasattr(record, "event_data"):
            record.event_data = redact(record.event_data)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if hasattr(record, "event_data"):
            payload.update(event_data=record.event_data)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(redact(payload), default=str)


class ConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = redact(super().format(record))
        event_data = getattr(record, "event_data", None)
        if event_data:
            return f"{base} {json.dumps(event_data, default=str)}"
        return base


def _handler(path: Path | None, formatter: logging.Formatter, level: int) -> logging.Handler:
    if path is None:
        handler: logging.Handler = logging.StreamHandler(sys.stdout)
    else:
        handler = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    handler.setLevel(level)
    handler.setFormatter(formatter)
    handler.addFilter(RequestContextFilter())
    return handler


def configure_logging(config: Settings) -> None:
    """Configure app, access, error, LLM, ingestion, audit and ML log files."""
    config.log_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, config.log_level, logging.INFO)
    formatter: logging.Formatter
    if config.log_format == "json":
        formatter = JsonFormatter()
    else:
        formatter = ConsoleFormatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")

    base_logger = logging.getLogger("evpal")
    base_logger.handlers.clear()
    base_logger.setLevel(level)
    base_logger.propagate = False
    base_logger.addHandler(_handler(None, formatter, level))
    base_logger.addHandler(_handler(config.log_dir / "app.log", formatter, level))

    for name, filename, file_level in (
        ("access", "access.log", logging.INFO),
        ("error", "error.log", logging.ERROR),
        ("llm", "llm.log", logging.INFO),
        ("ingestion", "ingestion.log", logging.INFO),
        ("audit", "audit.log", logging.INFO),
        ("ml", "ml.log", logging.INFO),
    ):
        channel = logging.getLogger(f"evpal.{name}")
        channel.handlers.clear()
        channel.setLevel(level)
        channel.propagate = True
        channel.addHandler(_handler(config.log_dir / filename, formatter, file_level))

    log_event("app", "startup", level=logging.INFO, database_url=_mask_database_url(config.database_url),
              log_format=config.log_format, gemini_configured=config.gemini_configured, gemini_model=config.gemini_model)


def _mask_database_url(url: str) -> str:
    return re.sub(r"://([^:/]+):[^@]+@", r"://\1:***REDACTED***@", url)


def log_event(channel: str, event: str, *, level: int = logging.INFO, **data: Any) -> None:
    logger = logging.getLogger(f"evpal.{channel}")
    exc_info = data.pop("exc_info", None)
    logger.log(level, event, extra={"event_data": {"event": event, **data}}, exc_info=exc_info)
