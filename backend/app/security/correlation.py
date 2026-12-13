import contextvars
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default=""
)

logger = logging.getLogger("merchantop")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)


def _get_header(scope: Scope, name: bytes) -> str | None:
    target = name.lower()
    for key, value in scope.get("headers", ()):
        if key.lower() == target:
            return bytes(value).decode("latin-1")
    return None


def _is_logged_path(path: str) -> bool:
    return path in ("/mcp", "/api") or path.startswith(("/mcp/", "/api/"))


def _route_area(path: str) -> str:
    if path == "/mcp" or path.startswith("/mcp/"):
        return "MCP"
    return "API"


class CorrelationLoggingMiddleware:
    """Pure-ASGI correlation ID and secret-redacted JSON access logging middleware."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        inbound_id = _get_header(scope, b"x-request-id")
        if inbound_id and REQUEST_ID_PATTERN.fullmatch(inbound_id):
            request_id = inbound_id
        else:
            request_id = str(uuid.uuid4())

        scope.setdefault("state", {})["request_id"] = request_id
        ctx_token = request_id_ctx.set(request_id)

        start_time = time.monotonic()
        status_code = 500
        response_started = False
        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                raw_headers = [
                    (k, v)
                    for k, v in message.get("headers", ())
                    if k.lower() != b"x-request-id"
                ]
                raw_headers.append((b"x-request-id", request_id.encode("ascii")))
                message["headers"] = raw_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            if response_started:
                raise
            logger.error(
                json.dumps(
                    {
                        "event": "API Error",
                        "request_id": request_id,
                        "code": "INTERNAL_ERROR",
                        "status": 500,
                        "path": path,
                        "error_type": type(exc).__name__,
                    }
                )
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected internal error occurred.",
                    "request_id": request_id,
                },
            )
            await response(scope, receive, send_wrapper)
        finally:
            duration = time.monotonic() - start_time
            if _is_logged_path(path):
                area = _route_area(path)
                payload = {
                    "time": datetime.now(UTC).isoformat(),
                    "level": "INFO",
                    "request_id": request_id,
                    "area": area,
                    "path": path,
                    "method": method,
                    "status": status_code,
                    "duration_s": round(duration, 3),
                    "message": (
                        f"{area} Request path={path} method={method} "
                        f"status={status_code} duration={duration:.3f}s"
                    ),
                }
                logger.info(json.dumps(payload))
            request_id_ctx.reset(ctx_token)
