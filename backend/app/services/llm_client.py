"""Provider boundary for optional, grounded Gemini explanations.

No prompt/response text is logged or stored.  This module only passes the
caller-supplied grounded context to Gemini; it never computes EV figures.
"""

from __future__ import annotations

import json
import random
import time
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Any

from app.config import Settings, settings
from app.errors import (
    LLMAuthError, LLMModelNotFoundError, LLMNotConfiguredError,
    LLMOverloadedError, LLMRateLimitError, LLMTimeoutError, LLMUnavailableError,
)
from app.metrics import metrics
from app.observability import log_event, redact, request_id_ctx


class LLMClient(ABC):
    """Small provider-neutral contract; callers can pass audit metadata."""

    @abstractmethod
    def generate(
        self, prompt: str, system: str, json_schema: dict | None = None, *,
        purpose: str = "explain", tab: str | None = None,
    ) -> str | dict:
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> bool:
        raise NotImplementedError


class GeminiClient(LLMClient):
    provider = "gemini"

    def __init__(self, config: Settings = settings):
        self.config = config
        if not config.gemini_api_key:
            self._client = None
            return
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMUnavailableError() from exc
        self._types = types
        # google-genai HttpOptions.timeout is in milliseconds, whereas the
        # public EV Pal setting is deliberately specified in seconds.
        self._client = genai.Client(
            api_key=config.gemini_api_key,
            http_options=types.HttpOptions(timeout=int(config.llm_timeout_s * 1000)),
        )

    def generate(
        self, prompt: str, system: str, json_schema: dict | None = None, *,
        purpose: str = "explain", tab: str | None = None,
    ) -> str | dict:
        if self._client is None:
            raise LLMNotConfiguredError()

        started = time.perf_counter()
        attempts = 0
        status = "failed"
        input_tokens = output_tokens = None
        model_used = self.config.gemini_model
        try:
            try:
                text, input_tokens, output_tokens, attempts = self._generate_with_retries(
                    model=self.config.gemini_model, prompt=prompt, system=system,
                    json_schema=json_schema, max_retries=self.config.llm_max_retries,
                )
            except Exception as primary_exc:
                fallback = self.config.gemini_fallback_model
                if not fallback or fallback == self.config.gemini_model:
                    raise self._map_error(primary_exc) from primary_exc
                log_event("llm", "gemini_fallback", primary_model=self.config.gemini_model,
                          fallback_model=fallback, purpose=purpose, tab=tab, status="attempt")
                try:
                    text, input_tokens, output_tokens, fallback_attempts = self._generate_with_retries(
                        model=fallback, prompt=prompt, system=system, json_schema=json_schema, max_retries=0,
                    )
                    attempts += fallback_attempts
                    model_used = fallback
                except Exception as fallback_exc:
                    raise self._map_error(fallback_exc) from fallback_exc
            status = "success"
            return json.loads(text) if json_schema else text
        finally:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            metrics.record_llm(status)
            log_event(
                "llm", "gemini_generate", provider=self.provider, model=model_used,
                purpose=purpose, tab=tab, status=status, latency_ms=latency_ms,
                input_tokens=input_tokens, output_tokens=output_tokens, retry_count=attempts,
            )
            self._record_call(status, latency_ms, input_tokens, output_tokens, model_used, purpose, tab)

    def _generate_with_retries(
        self, *, model: str, prompt: str, system: str, json_schema: dict | None, max_retries: int,
    ) -> tuple[str, int | None, int | None, int]:
        retries = 0
        while True:
            try:
                config_args: dict[str, Any] = {"system_instruction": system}
                if json_schema:
                    config_args.update({"response_mime_type": "application/json", "response_json_schema": json_schema})
                response = self._client.models.generate_content(
                    model=model, contents=prompt,
                    config=self._types.GenerateContentConfig(**config_args),
                )
                usage = getattr(response, "usage_metadata", None)
                return (
                    response.text or "",
                    getattr(usage, "prompt_token_count", None) if usage else None,
                    getattr(usage, "candidates_token_count", None) if usage else None,
                    retries,
                )
            except Exception as exc:
                http_status = self._status_code(exc)
                log_event(
                    "llm", "gemini_error", level=30, error_class=type(exc).__name__,
                    http_status=http_status, message=str(redact(str(exc)))[:200], attempt=retries + 1,
                    model=model,
                )
                if not self._is_retryable(exc) or retries >= max_retries:
                    raise
                retries += 1
                time.sleep(min(4.0, 0.5 * (2 ** (retries - 1))) + random.uniform(0, 0.15))

    def health_check(self) -> bool:
        if self._client is None:
            raise LLMNotConfiguredError()
        answer = self.generate(
            "Reply with the word OK.", "You are a service readiness check. Reply only with OK.",
            purpose="readiness_check", tab="meta",
        )
        return bool(answer)

    def _record_call(
        self, status: str, latency_ms: float, input_tokens: int | None, output_tokens: int | None,
        model: str, purpose: str, tab: str | None,
    ) -> None:
        """Persist metadata only. Observability must never break a request."""
        try:
            from app.db.database import get_session_factory
            from app.db.repositories import LLMCallRepository
            session = get_session_factory()()
            try:
                LLMCallRepository(session).record(
                    request_id=request_id_ctx.get(), provider=self.provider, model=model,
                    purpose=purpose, tab=tab, status=status, latency_ms=latency_ms,
                    input_tokens=input_tokens, output_tokens=output_tokens,
                )
            finally:
                session.close()
        except Exception:
            return

    @staticmethod
    def _status_code(exc: Exception) -> int | None:
        for attr in ("status_code", "code"):
            value = getattr(exc, attr, None)
            if callable(value):
                value = value()
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
        response = getattr(exc, "response", None)
        try:
            return int(getattr(response, "status_code", None))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_timeout(exc: Exception) -> bool:
        return (
            isinstance(exc, TimeoutError)
            or "timeout" in type(exc).__name__.lower()
            or "timeout" in str(exc).lower()
        )

    def _is_retryable(self, exc: Exception) -> bool:
        status = self._status_code(exc)
        return self._is_timeout(exc) or status == 429 or (status is not None and 500 <= status < 600)

    def _map_error(self, exc: Exception):
        status = self._status_code(exc)
        if self._is_timeout(exc):
            return LLMTimeoutError()
        if status == 404:
            return LLMModelNotFoundError()
        if status in (400, 401, 403):
            return LLMAuthError()
        if status == 429:
            return LLMRateLimitError()
        if status == 503:
            return LLMOverloadedError()
        return LLMUnavailableError()


@lru_cache(maxsize=1)
def get_llm_client() -> LLMClient:
    return GeminiClient()
