# ADR-004: MCP Transport and Routing

## 1. Status
Accepted & Implemented (Phases 2A & 3: `backend/app/main.py`, `backend/app/config.py`, `backend/app/security/`, `backend/tests/test_mcp_integration.py`)

## 2. Context
Phase 0 audit and direct SDK inspection of installed `mcp==2.2.0` revealed two critical routing and transport findings in [backend/app/main.py](file:///c:/MerchantOp/backend/app/main.py#L93-L106):
1. `MCPServer.streamable_http_app()` defaults `streamable_http_path="/mcp"`. Mounting it onto FastAPI via `app.mount("/mcp", mcp_asgi_app)` nests the route to **`/mcp/mcp`**. Verified empirically: `GET /mcp` and `POST /mcp` return `307 Temporary Redirect` to `/mcp/`, which returns `404 Not Found`. Meanwhile, `test_mcp_integration.py:55` hardcodes `http://127.0.0.1/mcp/mcp`, and all docs/UI advertise `/mcp`.
2. `MCPServer.streamable_http_app()` defaults `host="127.0.0.1"` and enables `TransportSecurityMiddleware` (`enable_dns_rebinding_protection=True`). Verified empirically: requests with `Host: 127.0.0.1` (without port) or production domain hosts are rejected with **`421 Misdirected Request` (`Invalid Host header`)**. `test_mcp_integration.py:12-16` currently masks this by monkeypatching `TransportSecurityMiddleware._validate_host`.
3. `main.py:13,32` uses `@app.middleware("http")` (`BaseHTTPMiddleware`), which wraps responses in an internal task/stream buffer that can interfere with streaming HTTP responses and AnyIO cancel scopes.

## 3. Problem
How should MerchantOp mount and configure `MCPServer` (`mcp>=2.2.0`) so that:
1. The official Streamable HTTP endpoint is reliably served at **`/mcp`** (supporting `POST`, `GET`, `DELETE` per MCP Streamable HTTP spec without 307/404 redirects).
2. Host-header / DNS-rebinding security remains enabled and configurable for production domains without monkeypatching in tests.
3. Streaming responses and session lifespans operate cleanly alongside FastAPI routes (`/health`, `/ready`, `/api/*`).

## 4. Options Considered

### Option A: Keep `app.mount("/mcp", ...)` with `streamable_http_path="/"`
- **Rejected:** Starlette's `Mount("/mcp", ...)` enforces trailing-slash canonicalization (`/mcp` -> `307 /mcp/`), which breaks strict MCP clients that send `POST /mcp` without following POST redirects or lose `Authorization` headers across redirects.

### Option B: Mount `mcp_asgi_app` at `"/"` with `streamable_http_path="/mcp"` (Explicit FastAPI Routes First)
- Verified empirically in Phase 1A against `mcp==2.2.0`: registering FastAPI routes (`/health`, `/ready`, `/api/*`) before `app.mount("/", mcp_asgi_app)` allows FastAPI to match its explicit routes first and delegates `/mcp` directly to `MCPServer.streamable_http_app(streamable_http_path="/mcp")` with **zero `307` redirects** and exact **`POST /mcp`** handling.

### Option C: Legacy SSE (`/sse` + `/messages`) alongside Streamable HTTP
- **Rejected:** Explicitly out of scope; Streamable HTTP is the single canonical MCP transport in `mcp>=2.2.0`.

## 5. Decision
1. **Transport:** Use **Streamable HTTP exclusively** (`mcp>=2.2.0` `MCPServer.streamable_http_app`). Do **not** add `/sse`, `/events`, or WebSocket transports.
2. **Exact `/mcp` Routing:** Configure `mcp_server.streamable_http_app(streamable_http_path="/mcp", transport_security=...)` and register it directly on FastAPI as `Route("/mcp", endpoint=mcp_asgi_app, include_in_schema=False)` after `/health`, `/ready`, and `/api/*` (preserving FastAPI `405 Method Not Allowed` responses on `/api/*` and returning `404` on `/mcp/mcp`).
3. **Configurable Transport Security (No Monkeypatching):** Populate `TransportSecuritySettings` from `Settings`:
   - `enable_dns_rebinding_protection = True` (always active)
   - `allowed_hosts` from `MERCHANTOP_MCP_ALLOWED_HOSTS` (defaulting locally to `["127.0.0.1:*", "localhost:*", "[::1]:*"]`, rejecting empty values and wildcards `*` / `*:*` / `*.domain`, and requiring explicit merchant domains in production)
   - `allowed_origins` from `MERCHANTOP_MCP_ALLOWED_ORIGINS` (defaulting locally to `["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]`; optional empty `""` disables cross-origin requests; wildcards rejected).
4. **Pure ASGI Middleware:** Replace `@app.middleware("http")` (`BaseHTTPMiddleware`) in `main.py` with pure ASGI middleware classes for correlation logging, rate limiting, and MCP Bearer auth so streaming responses and AnyIO task scopes are never buffered or corrupted.
5. **Lifespan Management:** Continue entering `mcp_asgi_app.router.lifespan_context` inside FastAPI's `lifespan` alongside the shared `httpx.AsyncClient` lifecycle.

## 6. Rationale
- Directly eliminates the `/mcp/mcp` bug and the `307` redirect hazard on `POST /mcp` without modifying SDK internals or disabling DNS-rebinding security.
- Preserves OpenAPI docs (`/docs`, `/openapi.json`), `/health`, `/ready`, and `/api/*` precedence in FastAPI's route list before the root fallback mount.
- Pure ASGI middleware avoids Starlette `BaseHTTPMiddleware` streaming/cancel-scope pitfalls, improving test stability (`test_mcp_integration.py` should no longer need `cancel scope` suppression hacks when run properly).

## 7. Trade-offs
- Because `app.mount("/", mcp_asgi_app)` acts as the fallback mount at the end of `app.routes`, any unknown path not matched by FastAPI routes passes to `mcp_asgi_app` (which returns `404`), which is standard Starlette sub-app mounting behavior.
- Operators deploying behind a reverse proxy or custom domain must include their public `Host` header in `MERCHANTOP_ALLOWED_HOSTS` (documented clearly in deployment docs).

## 8. Security Implications
- **DNS Rebinding Protection Active:** `TransportSecurityMiddleware` remains enabled by default; forged `Host` or `Origin` headers receive `421 Misdirected Request` / `403`.
- **Auth Before Session Manager:** Pure ASGI Bearer token verification (`ADR-002`) executes *before* forwarding requests into `mcp_asgi_app`, preventing unauthenticated callers from allocating Streamable HTTP sessions in `StreamableHTTPSessionManager` (`max_sessions` exhaustion).

## 9. Consequences
- `backend/app/main.py` will switch from `app.mount("/mcp", ...)` to `app.mount("/", ...)` after FastAPI routes, with pure ASGI middlewares.
- `backend/tests/test_mcp_integration.py` will target `http://127.0.0.1/mcp` (or `http://testserver/mcp`) and remove the `_validate_host` monkeypatch.
- Legacy docs claiming `/mcp` works will finally match runtime reality.

## 10. Acceptance Criteria
1. `POST /mcp` with `initialize`, `tools/list`, and `tools/call` succeeds directly via `mcp.client.streamable_http.streamable_http_client(".../mcp")` with `200 OK` (no `307` redirect, no `/mcp/mcp`).
2. `GET /health`, `GET /ready`, and `GET /api/orders` continue routing through FastAPI normally.
3. Requests to `/mcp` with an unauthorized `Host` header fail DNS-rebinding protection (`421`) without test monkeypatching, while configured `MERCHANTOP_ALLOWED_HOSTS` succeed.
4. No `/sse` or `/events` endpoint exists on the app.
