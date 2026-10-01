from fastapi import FastAPI, Request
from pydantic import BaseModel

from app.mcp.server import mcp_server
from app.security.rate_limit import rate_limit_middleware

app = FastAPI(title="MerchantOp MCP Connector")

from app.api.router import router as api_router

app.include_router(api_router)

app.middleware("http")(rate_limit_middleware)


import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger("merchantop")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        '{"time": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s"}'
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)


@app.middleware("http")
async def logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Any]]
) -> Any:
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time

    # Minimal structured log
    if request.url.path.startswith("/mcp"):
        logger.info(
            f"MCP Request path={request.url.path} method={request.method} status={response.status_code} duration={process_time:.3f}s"
        )

    return response


class HealthResponse(BaseModel):
    status: str


@app.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(status="ok")


from contextlib import asynccontextmanager

from fastapi import Request
from fastapi.responses import JSONResponse

from app.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    NotFoundError,
)


@app.exception_handler(ConfigurationError)
async def config_error_handler(
    request: Request, exc: ConfigurationError
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"message": str(exc)})


@app.exception_handler(NotFoundError)
async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"message": str(exc)})


@app.exception_handler(AuthenticationError)
async def auth_handler(request: Request, exc: AuthenticationError) -> JSONResponse:
    return JSONResponse(status_code=401, content={"message": str(exc)})


@app.exception_handler(AuthorizationError)
async def authz_handler(request: Request, exc: AuthorizationError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"message": str(exc)})


mcp_asgi_app = mcp_server.streamable_http_app()


from collections.abc import AsyncGenerator


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    async with mcp_asgi_app.router.lifespan_context(app):
        yield


app.router.lifespan_context = lifespan
app.mount("/mcp", mcp_asgi_app)
