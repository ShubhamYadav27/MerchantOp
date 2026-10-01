import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request

from app.config import settings


class InMemoryRateLimiter:
    def __init__(self, requests: int, window_seconds: int):
        self.requests = requests
        self.window_seconds = window_seconds
        # Stores list of timestamps per IP
        self._history: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, client_ip: str) -> bool:
        current_time = time.time()
        cutoff = current_time - self.window_seconds

        # Prune old requests
        history = self._history[client_ip]
        self._history[client_ip] = [ts for ts in history if ts > cutoff]

        if len(self._history[client_ip]) >= self.requests:
            return False

        self._history[client_ip].append(current_time)
        return True


# Global instance for the application
limiter = InMemoryRateLimiter(
    requests=settings.merchantop_rate_limit_requests,
    window_seconds=settings.merchantop_rate_limit_window_seconds,
)


async def rate_limit_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Any]]
) -> Any:
    # Only rate limit the MCP endpoint
    if request.url.path.startswith("/mcp"):
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.is_allowed(client_ip):
            # Using 429 Too Many Requests
            # But wait, MCP over streamable HTTP might expect normal HTTP codes.
            # Starlette app returns 429 directly.
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=429, content={"error": "Merchant API rate limit exceeded."}
            )

    return await call_next(request)
