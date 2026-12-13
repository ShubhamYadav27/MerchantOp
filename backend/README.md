# MerchantOp Backend

FastAPI + official Python MCP SDK (`mcp>=2.2.0`) backend exposing read-only WooCommerce operations through canonical Streamable HTTP (`/mcp`) and controlled internal REST endpoints (`/api/*`).

## Current Implementation Status (Through Phase 3)

### Phase 2A — Security Middleware & Authentication
- Pure-ASGI middleware order: `CorrelationLoggingMiddleware` -> `RateLimitMiddleware` -> `AuthMiddleware` -> FastAPI/MCP routes.
- Fail-closed Bearer token auth on `/mcp` (`MERCHANTOP_MCP_API_KEY` + optional `MERCHANTOP_MCP_API_KEY_SECONDARY` rotation).
- Fail-closed `X-Internal-API-Key` auth on `/api/*`.
- Sliding-window rate limiter with stale bucket eviction and strict `MERCHANTOP_TRUSTED_PROXIES` CIDR parsing.
- Validated `X-Request-ID` correlation headers and secret-redacted structured JSON logs.
- `/health` (liveness) and `/ready` (local config readiness) exempt from auth and rate limiting.

### Phase 2B — Reliability & WooCommerce Hardening
- Lifespan-managed shared `httpx.AsyncClient` with explicit timeouts, pooling limits, and `follow_redirects=False` (`3xx` -> `ConfigurationError` `503`).
- `BACKEND_ROOT / ".env"` resolution independent of CWD and `*_FILE` secret loading (env vars take precedence).
- Bounded transient `GET` retries (`0..5`) with capped `Retry-After` (`10.0s`), defensive `X-WP-Total`/`X-WP-TotalPages` parsing, and full error mapping (`502`/`503`/`504`/`429`/`422`/`404`/`500`).
- Bounded 5-page (`250` items max) low-stock scan with `LowStockResponse` scan/truncation metadata and finite numeric (`int | float | None`) stock support.

### Phase 3 — Canonical `/mcp` Routing & Protocol Contract Alignment
- `MCPServer.streamable_http_app(streamable_http_path="/mcp", transport_security=...)` mounted at `"/"` after FastAPI routes, making `/mcp` the sole MCP endpoint (`POST`/`GET`/`DELETE`) and eliminating `/mcp/mcp` (`404 Not Found`).
- `TransportSecuritySettings` configured via `MERCHANTOP_MCP_ALLOWED_HOSTS` and `MERCHANTOP_MCP_ALLOWED_ORIGINS` (strict local defaults, wildcards rejected).
- Exact five tools (`list_orders`, `get_order`, `search_products`, `get_product`, `low_stock_products`) with `ToolAnnotations`, strict validation (`search` on `list_orders` and `search_products`, non-empty trimmed filters, `StrictInt` IDs/bounds), Pydantic structured outputs (`outputSchema` / `structuredContent`), and `ToolError` (`isError=True`). REST `GET /api/products` retains `query` unchanged.

## Verification & Scope Notes
- Offline automated tests mock WooCommerce via `respx` (`@pytest.mark.live` is opt-in and deselected by default; live WooCommerce integration is NOT VERIFIED).
- Planned future backend/platform work: Phase 4 (dashboard auth integration), Phase 6 (Agent Skill packaging), and Phase 7 (Docker/CI).
