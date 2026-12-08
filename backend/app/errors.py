"""Safe errors returned by API services without exposing internal causes."""


class AppError(Exception):
    def __init__(self, error_code: str, message: str, *, status_code: int = 503):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.status_code = status_code


class LLMNotConfiguredError(AppError):
    def __init__(self):
        super().__init__("LLM_NOT_CONFIGURED", "AI explanation is unavailable because Gemini is not configured.")


class LLMAuthError(AppError):
    def __init__(self):
        super().__init__("LLM_AUTH_FAILED", "AI explanation is unavailable because Gemini authentication failed.", status_code=502)


class LLMModelNotFoundError(AppError):
    def __init__(self):
        super().__init__("LLM_MODEL_NOT_FOUND", "AI explanation is unavailable because the configured Gemini model is not available.", status_code=502)


class LLMRateLimitError(AppError):
    def __init__(self):
        super().__init__("LLM_RATE_LIMITED", "AI explanation is temporarily rate limited. Please try again shortly.", status_code=429)


class LLMTimeoutError(AppError):
    def __init__(self):
        super().__init__("LLM_TIMEOUT", "AI explanation timed out. Please try again.", status_code=504)


class LLMUnavailableError(AppError):
    def __init__(self):
        super().__init__("LLM_UNAVAILABLE", "AI explanation is temporarily unavailable. Calculations and rankings are unaffected.")


class LLMOverloadedError(AppError):
    def __init__(self):
        super().__init__("LLM_OVERLOADED", "AI explanation is temporarily overloaded. Please try again shortly.", status_code=503)
