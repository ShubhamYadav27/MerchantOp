import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from starlette.routing import Route

from app.api.router import router as api_router
from app.clients.woocommerce import create_shared_http_client, set_shared_http_client
from app.config import Settings, settings
from app.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    ConnectionError,
    InvalidResponseError,
    NotFoundError,
    RateLimitError,
    TimeoutError,
    UpstreamServerError,
)
from app.mcp.server import mcp_server
from app.security import (
    AuthMiddleware,
    CorrelationLoggingMiddleware,
    InMemoryRateLimiter,
    RateLimitMiddleware,
    request_id_ctx,
)
from app.security.correlation import logger


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: str
    reason: str | None = None


def _get_request_id(request: Request) -> str:
    state_id = getattr(request.state, "request_id", None)
    if isinstance(state_id, str) and state_id:
        return state_id
    return request_id_ctx.get() or ""


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    exc: Exception,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    request_id = _get_request_id(request)
    log_payload = {
        "event": "API Error",
        "request_id": request_id,
        "code": code,
        "status": status_code,
        "path": request.url.path,
        "error_type": type(exc).__name__,
    }
    if status_code >= 500:
        logger.error(json.dumps(log_payload))
    else:
        logger.warning(json.dumps(log_payload))

    content: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id,
    }
    if details is not None:
        content["details"] = details
    return JSONResponse(status_code=status_code, content=content)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application and canonical /mcp Streamable HTTP mount."""
    active_settings = custom_settings if custom_settings is not None else settings
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(active_settings.mcp_allowed_hosts),
        allowed_origins=list(active_settings.mcp_allowed_origins),
    )
    mcp_asgi_app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        transport_security=transport_security,
    )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
        wc_http_client = create_shared_http_client()
        fastapi_app.state.wc_http_client = wc_http_client
        set_shared_http_client(wc_http_client)
        try:
            async with mcp_asgi_app.router.lifespan_context(mcp_asgi_app):
                yield
        finally:
            set_shared_http_client(None)
            fastapi_app.state.wc_http_client = None
            await wc_http_client.aclose()

    fastapi_app = FastAPI(title="MerchantOp MCP Connector", lifespan=lifespan)
    fastapi_app.state.settings = active_settings
    fastapi_app.state.wc_http_client = None
    fastapi_app.state.mcp_asgi_app = mcp_asgi_app
    fastapi_app.state.rate_limiter = InMemoryRateLimiter(
        requests=active_settings.merchantop_rate_limit_requests,
        window_seconds=active_settings.merchantop_rate_limit_window_seconds,
    )

    fastapi_app.include_router(api_router)

    # Starlette add_middleware inserts at index 0 and wraps in reverse order.
    # Execution outer -> inner: CorrelationLoggingMiddleware -> RateLimitMiddleware -> AuthMiddleware -> app
    fastapi_app.add_middleware(AuthMiddleware)
    fastapi_app.add_middleware(RateLimitMiddleware)
    fastapi_app.add_middleware(CorrelationLoggingMiddleware)

    @fastapi_app.get("/health", response_model=HealthResponse)
    def health_check() -> HealthResponse:
        return HealthResponse(status="ok")

    @fastapi_app.get("/ready", response_model=ReadinessResponse)
    def readiness_check(request: Request) -> ReadinessResponse | JSONResponse:
        configured_settings = getattr(request.app.state, "settings", active_settings)
        is_ready, reason = configured_settings.check_readiness()
        if not is_ready:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "reason": reason},
            )
        return ReadinessResponse(status="ready")

    @fastapi_app.exception_handler(ConfigurationError)
    async def config_error_handler(
        request: Request, exc: ConfigurationError
    ) -> JSONResponse:
        return _error_response(
            request,
            503,
            "CONFIGURATION_ERROR",
            str(exc),
            exc,
        )

    @fastapi_app.exception_handler(AuthenticationError)
    async def upstream_auth_handler(
        request: Request, exc: AuthenticationError
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "UPSTREAM_AUTH_FAILED",
            "Merchant API authentication failed.",
            exc,
        )

    @fastapi_app.exception_handler(AuthorizationError)
    async def upstream_authz_handler(
        request: Request, exc: AuthorizationError
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "UPSTREAM_ACCESS_DENIED",
            "Merchant API access is forbidden.",
            exc,
        )

    @fastapi_app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(
            request,
            404,
            "NOT_FOUND",
            "The requested merchant resource was not found.",
            exc,
        )

    @fastapi_app.exception_handler(RateLimitError)
    async def upstream_rate_limit_handler(
        request: Request, exc: RateLimitError
    ) -> JSONResponse:
        return _error_response(
            request,
            429,
            "UPSTREAM_RATE_LIMIT",
            "Merchant API rate limit reached.",
            exc,
        )

    @fastapi_app.exception_handler(TimeoutError)
    async def upstream_timeout_handler(
        request: Request, exc: TimeoutError
    ) -> JSONResponse:
        return _error_response(
            request,
            504,
            "UPSTREAM_TIMEOUT",
            "Merchant API request timed out.",
            exc,
        )

    @fastapi_app.exception_handler(ConnectionError)
    async def upstream_connection_handler(
        request: Request, exc: ConnectionError
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "UPSTREAM_UNAVAILABLE",
            "Unable to connect to merchant API.",
            exc,
        )

    @fastapi_app.exception_handler(UpstreamServerError)
    async def upstream_server_handler(
        request: Request, exc: UpstreamServerError
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "UPSTREAM_UNAVAILABLE",
            "Merchant API is temporarily unavailable.",
            exc,
        )

    @fastapi_app.exception_handler(InvalidResponseError)
    async def invalid_response_handler(
        request: Request, exc: InvalidResponseError
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "INVALID_UPSTREAM_RESPONSE",
            "Merchant API returned an invalid response.",
            exc,
        )

    @fastapi_app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_details = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "Invalid value")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "Invalid request parameters.",
            exc,
            details=sanitized_details,
        )

    @fastapi_app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "Invalid request parameters.",
            exc,
        )

    @fastapi_app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        code_map = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
        }
        code = code_map.get(exc.status_code, "HTTP_ERROR")
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _error_response(request, exc.status_code, code, detail, exc)

    @fastapi_app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        return _error_response(
            request,
            500,
            "INTERNAL_ERROR",
            "An unexpected internal error occurred.",
            exc,
        )

    # Register exact /mcp Streamable HTTP route without a root catch-all Mount("/"),
    # preserving 405 Method Not Allowed on FastAPI routes (/api/*) and 404 on /mcp/mcp.
    fastapi_app.router.routes.append(
        Route("/mcp", endpoint=mcp_asgi_app, include_in_schema=False)
    )
    return fastapi_app


app = create_app()
