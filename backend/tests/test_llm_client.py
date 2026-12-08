from pathlib import Path

import pytest

from app.config import Settings
from app.errors import LLMAuthError, LLMModelNotFoundError, LLMOverloadedError, LLMRateLimitError, LLMTimeoutError, LLMUnavailableError
from app.observability import configure_logging, log_event, redact, request_id_ctx
from app.services.llm_client import GeminiClient


class FakeTypes:
    class GenerateContentConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs


class Response:
    text = "Grounded explanation"

    class usage_metadata:
        prompt_token_count = 11
        candidates_token_count = 7


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeGemini:
    def __init__(self, outcomes):
        self.models = FakeModels(outcomes)


class HttpError(Exception):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"http {status_code}")


class SdkTimeoutException(Exception):
    pass


TEST_ARTIFACT_DIR = Path(__file__).resolve().parent / "_runtime_artifacts"


def config(*, retries=0, fallback="fallback-model"):
    TEST_ARTIFACT_DIR.mkdir(exist_ok=True)
    return Settings(
        database_url=f"sqlite:///{TEST_ARTIFACT_DIR / 'test.db'}", log_format="json", log_level="INFO", log_dir=TEST_ARTIFACT_DIR,
        gemini_api_key="test-key", gemini_model="primary-model", gemini_fallback_model=fallback,
        llm_timeout_s=2.5, llm_max_retries=retries,
    )


def fake_client(outcomes, *, retries=0, fallback="fallback-model"):
    client = object.__new__(GeminiClient)
    client.config = config(retries=retries, fallback=fallback)
    client._types = FakeTypes
    client._client = FakeGemini(outcomes)
    return client


def test_redaction_keeps_token_counts_but_masks_secrets():
    event = redact({"input_tokens": 11, "output_tokens": 7, "api_key": "secret", "user_email": "person@example.com"})
    assert event["input_tokens"] == 11
    assert event["output_tokens"] == 7
    assert event["api_key"] == "***REDACTED***"
    assert event["user_email"] == "***REDACTED***"


def test_timeout_setting_converts_seconds_to_milliseconds(monkeypatch):
    from google import genai
    from google.genai import types
    captured = {}

    class HttpOptions:
        def __init__(self, *, timeout):
            captured["timeout"] = timeout

    monkeypatch.setattr(types, "HttpOptions", HttpOptions)
    monkeypatch.setattr(genai, "Client", lambda **kwargs: captured.setdefault("client", kwargs))
    GeminiClient(config())
    assert captured["timeout"] == 2500


def test_sdk_timeout_is_retried_and_returns_explanation(monkeypatch):
    client = fake_client([SdkTimeoutException("request timed out"), Response()], retries=1, fallback=None)
    monkeypatch.setattr("app.services.llm_client.time.sleep", lambda _seconds: None)
    assert client.generate("p", "s", tab="tco") == "Grounded explanation"
    assert len(client._client.models.calls) == 2


@pytest.mark.parametrize(("status", "error"), [
    (404, LLMModelNotFoundError), (400, LLMAuthError), (401, LLMAuthError), (403, LLMAuthError),
    (429, LLMRateLimitError), (503, LLMOverloadedError), (500, LLMUnavailableError),
])
def test_http_errors_have_safe_specific_mapping(status, error):
    client = fake_client([])
    assert isinstance(client._map_error(HttpError(status)), error)


def test_sdk_timeout_maps_to_timeout():
    client = fake_client([])
    assert isinstance(client._map_error(SdkTimeoutException("socket timeout")), LLMTimeoutError)


def test_fallback_model_is_used_after_primary_failure():
    client = fake_client([HttpError(503), Response()], retries=0)
    assert client.generate("p", "s", purpose="copilot_explanation", tab="tco") == "Grounded explanation"
    assert [call["model"] for call in client._client.models.calls] == ["primary-model", "fallback-model"]


def test_llm_and_access_logs_share_request_id():
    configure_logging(config())
    client = fake_client([Response()], fallback=None)
    token = request_id_ctx.set("request-log-4821")
    try:
        client.generate("p", "s", purpose="copilot_explanation", tab="tco")
        log_event("access", "request_complete", method="POST", path="/chat/explain", status_code=200, latency_ms=1.0)
    finally:
        request_id_ctx.reset(token)
    llm_line = (TEST_ARTIFACT_DIR / "llm.log").read_text(encoding="utf-8")
    access_line = (TEST_ARTIFACT_DIR / "access.log").read_text(encoding="utf-8")
    assert "request-log-4821" in llm_line and "request-log-4821" in access_line
    assert '"input_tokens": 11' in llm_line
    assert '"tab": "tco"' in llm_line
