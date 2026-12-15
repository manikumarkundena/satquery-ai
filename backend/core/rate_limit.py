"""Public deployment rate-limiting and quota-protection middleware."""

from __future__ import annotations

from collections import defaultdict, deque
import threading
import time
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_HEAVY_PREFIXES = (
    "/api/v1/analysis/run",
    "/api/v1/intelligence/spectral-index",
    "/api/v1/intelligence/temporal-compare",
    "/api/v1/multimodal/sar/analyze",
    "/api/v1/multimodal/fusion/analyze",
    "/api/v1/jobs",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
)

_LLM_PREFIXES = (
    "/api/v1/intelligence/query",
    "/api/v1/multimodal/query",
)


class SlidingWindowRateLimiter:
    """Thread-safe per-IP sliding-window rate limiter with optional daily LLM quota."""

    def __init__(
        self,
        general_rpm: int = 120,
        heavy_rpm: int = 15,
        llm_rpm: int = 20,
        llm_daily_limit: int = 250,
    ) -> None:
        self.general_rpm = general_rpm
        self.heavy_rpm = heavy_rpm
        self.llm_rpm = llm_rpm
        self.llm_daily_limit = llm_daily_limit
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._llm_day_key = ""
        self._llm_day_count = 0

    def check(self, client_ip: str, path: str) -> tuple[bool, int, str]:
        now = time.time()
        window = 60.0

        if any(path.startswith(p) for p in _HEAVY_PREFIXES):
            bucket_key = f"heavy:{client_ip}"
            limit = self.heavy_rpm
            reason = "Analysis rate limit exceeded. Please wait before launching another raster job."
        elif any(path.startswith(p) for p in _LLM_PREFIXES):
            bucket_key = f"llm:{client_ip}"
            limit = self.llm_rpm
            reason = "Query rate limit exceeded. Please wait a moment before asking another question."
        else:
            bucket_key = f"gen:{client_ip}"
            limit = self.general_rpm
            reason = "Too many requests. Please slow down."

        with self._lock:
            if any(path.startswith(p) for p in _LLM_PREFIXES):
                day_key = time.strftime("%Y-%m-%d", time.gmtime(now))
                if day_key != self._llm_day_key:
                    self._llm_day_key = day_key
                    self._llm_day_count = 0
                if self._llm_day_count >= self.llm_daily_limit:
                    return False, 60, "Daily external query quota reached."
                self._llm_day_count += 1

            q = self._buckets[bucket_key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window - (now - q[0])) + 1)
                return False, retry_after, reason
            q.append(now)
            return True, 0, ""


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforces public rate limits while bypassing health/readiness probes."""

    def __init__(self, app, limiter: SlidingWindowRateLimiter | None = None) -> None:
        super().__init__(app)
        self.limiter = limiter or SlidingWindowRateLimiter()

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        if path in ("/api/v1/health", "/api/v1/ready", "/docs", "/openapi.json"):
            return await call_next(request)

        # Skip rate limiting in TestClient unless explicitly tested
        client_ip = request.client.host if request.client else "unknown"
        if client_ip == "testclient" and request.headers.get("x-enforce-rate-limit") != "1":
            return await call_next(request)

        allowed, retry_after, reason = self.limiter.check(client_ip, path)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": reason, "retry_after_seconds": retry_after},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
