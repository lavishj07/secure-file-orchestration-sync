from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request, status

from server.errors import AppError
from shared.constants import ErrorCode


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            cutoff = now - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise AppError(
                    ErrorCode.RATE_LIMITED,
                    "Rate limit exceeded. Try again later.",
                    status.HTTP_429_TOO_MANY_REQUESTS,
                )
            bucket.append(now)


limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client:
        return request.client.host
    return "unknown"
