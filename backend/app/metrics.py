"""Small in-process metrics registry for the local MVP."""

from collections import Counter
from threading import Lock


class Metrics:
    def __init__(self):
        self._lock = Lock()
        self.request_count = 0
        self.error_count = 0
        self.total_latency_ms = 0.0
        self.llm_calls = Counter()

    def record_request(self, *, latency_ms: float, status_code: int) -> None:
        with self._lock:
            self.request_count += 1
            self.total_latency_ms += latency_ms
            if status_code >= 400:
                self.error_count += 1

    def record_llm(self, status: str) -> None:
        with self._lock:
            self.llm_calls[status] += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "request_count": self.request_count,
                "error_count": self.error_count,
                "error_rate": self.error_count / self.request_count if self.request_count else 0.0,
                "average_latency_ms": self.total_latency_ms / self.request_count if self.request_count else 0.0,
                "llm_calls": dict(self.llm_calls),
            }


metrics = Metrics()
