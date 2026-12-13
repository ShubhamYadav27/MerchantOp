import ipaddress
import math
import time
from collections import defaultdict

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.config import settings as default_settings


def is_mcp_path(path: str) -> bool:
    return path in ("/mcp", "/mcp/")


def is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def is_rate_limited_path(path: str) -> bool:
    if path in ("/health", "/ready"):
        return False
    return is_mcp_path(path) or is_api_path(path)


def _get_header_values(scope: Scope, name: bytes) -> list[str]:
    target = name.lower()
    values: list[str] = []
    for key, value in scope.get("headers", ()):
        if key.lower() == target:
            values.append(bytes(value).decode("latin-1"))
    return values


def resolve_client_ip(
    scope: Scope,
    trusted_proxies: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...],
) -> str:
    """Resolve client IP strictly, honoring X-Forwarded-For only from trusted proxies."""
    client = scope.get("client")
    peer_ip = str(client[0]) if client and client[0] else "unknown"

    if not trusted_proxies:
        return peer_ip

    try:
        peer_addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return peer_ip

    if not any(peer_addr in net for net in trusted_proxies):
        return peer_ip

    xff_headers = _get_header_values(scope, b"x-forwarded-for")
    if not xff_headers:
        return peer_ip

    combined = ",".join(xff_headers)
    hops = [part.strip() for part in combined.split(",")]
    if not hops or any(not hop for hop in hops):
        return peer_ip

    for hop in reversed(hops):
        try:
            hop_addr = ipaddress.ip_address(hop)
        except ValueError:
            # Malformed hop prevents trusting forwarded chain; fall back to peer IP
            return peer_ip
        if not any(hop_addr in net for net in trusted_proxies):
            return str(hop_addr)

    # All hops in X-Forwarded-For were trusted proxies
    return peer_ip


class InMemoryRateLimiter:
    """Sliding-window rate limiter with stale bucket eviction."""

    def __init__(self, requests: int, window_seconds: int) -> None:
        self.requests = requests
        self.window_seconds = window_seconds
        self._history: dict[str, list[float]] = defaultdict(list)
        self._last_sweep: float = time.monotonic()

    def prune_stale(self, now: float | None = None) -> None:
        """Remove empty or completely expired client IP buckets."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        stale_keys = [
            key
            for key, timestamps in self._history.items()
            if not timestamps or timestamps[-1] <= cutoff
        ]
        for key in stale_keys:
            del self._history[key]
        self._last_sweep = current

    def is_allowed(self, client_ip: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        if now - self._last_sweep >= max(1, self.window_seconds):
            self.prune_stale(now)

        existing = self._history.get(client_ip, [])
        active = [ts for ts in existing if ts > cutoff]

        if self.requests <= 0:
            if active:
                self._history[client_ip] = active
            elif client_ip in self._history:
                del self._history[client_ip]
            return False, max(1, self.window_seconds)

        if len(active) >= self.requests:
            self._history[client_ip] = active
            retry_after = max(1, math.ceil((active[0] + self.window_seconds) - now))
            return False, retry_after

        active.append(now)
        self._history[client_ip] = active
        return True, 0


class RateLimitMiddleware:
    """Pure-ASGI sliding-window rate-limiting middleware for /mcp* and /api/*."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _get_limiter_and_settings(
        self, scope: Scope
    ) -> tuple[InMemoryRateLimiter, Settings]:
        app = scope.get("app")
        state = getattr(app, "state", None)
        settings_obj: Settings = getattr(state, "settings", default_settings)
        limiter_obj: InMemoryRateLimiter | None = getattr(state, "rate_limiter", None)
        if limiter_obj is None:
            limiter_obj = InMemoryRateLimiter(
                requests=settings_obj.merchantop_rate_limit_requests,
                window_seconds=settings_obj.merchantop_rate_limit_window_seconds,
            )
            if state is not None:
                state.rate_limiter = limiter_obj
        return limiter_obj, settings_obj

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if not is_rate_limited_path(path):
            await self.app(scope, receive, send)
            return

        limiter_obj, settings_obj = self._get_limiter_and_settings(scope)
        client_ip = resolve_client_ip(scope, settings_obj.trusted_proxy_networks)
        allowed, retry_after = limiter_obj.is_allowed(client_ip)
        if not allowed:
            response = JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "error": "Rate limit exceeded",
                    "code": "RATE_LIMIT_EXCEEDED",
                },
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
