import hmac

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.config import settings as default_settings
from app.security.rate_limit import is_api_path, is_mcp_path


def _get_header(scope: Scope, name: bytes) -> str | None:
    target = name.lower()
    for key, value in scope.get("headers", ()):
        if key.lower() == target:
            return bytes(value).decode("latin-1")
    return None


def _extract_bearer_token(header_value: str | None) -> str | None:
    if not header_value:
        return None
    scheme, sep, token = header_value.strip().partition(" ")
    if not sep or scheme.lower() != "bearer":
        return None
    cleaned = token.strip()
    if not cleaned or " " in cleaned:
        return None
    return cleaned


def _constant_time_matches(provided: str | None, valid_keys: tuple[str, ...]) -> bool:
    if not provided or not valid_keys:
        return False
    matched = False
    for expected in valid_keys:
        if hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
            matched = True
    return matched


class AuthMiddleware:
    """Pure-ASGI fail-closed authentication middleware for /mcp* and /api/*."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _get_settings(self, scope: Scope) -> Settings:
        app = scope.get("app")
        state = getattr(app, "state", None)
        return getattr(state, "settings", default_settings)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if path in ("/health", "/ready"):
            await self.app(scope, receive, send)
            return

        settings_obj = self._get_settings(scope)

        if is_mcp_path(path):
            token = _extract_bearer_token(_get_header(scope, b"authorization"))
            if not _constant_time_matches(token, settings_obj.mcp_api_keys):
                response = JSONResponse(
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                    content={"error": "Unauthorized", "code": "UNAUTHORIZED"},
                )
                await response(scope, receive, send)
                return

        elif is_api_path(path):
            provided_key = _get_header(scope, b"x-internal-api-key")
            expected = settings_obj.merchantop_internal_api_key.strip()
            valid_keys = (expected,) if expected else ()
            if not _constant_time_matches(
                provided_key.strip() if provided_key else None, valid_keys
            ):
                response = JSONResponse(
                    status_code=401,
                    content={"error": "Unauthorized", "code": "UNAUTHORIZED"},
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
