# System Design — MerchantOp

**Document Status:** Stage A Architecture Baseline — Implemented Through Phase 5A (Phases 1–4 & 5A Complete; Live WooCommerce NOT VERIFIED; Phase 5B Live Gate, Phase 6 Packaging, and Phase 7 Dockerfiles/CI Pending)

**Target Deployment Model:** Stage A — Self-Hosted, Single-Merchant per Deployment (`ADR-001`)  
**Reconciliation Note:** This document supersedes `docs/architecture.md` where conflicts exist. Through Phase 5A, pure-ASGI middleware (`CorrelationLoggingMiddleware -> RateLimitMiddleware -> AuthMiddleware`), `/ready`, `app.state.wc_http_client` pooling, `urlparse` + `follow_redirects=False` (`503`), bounded `GET` retries + `X-WP-Total*` headers, bounded 5-page low-stock scanning, `/api/*` error handlers, direct `/mcp` mounting with `ToolError` (`isError=True`), dashboard signed HTTP-only cookie auth + CSRF + diagnostics, and offline live-test isolation are implemented. Dockerfiles/Compose hardening (Phase 7), Agent Skill packaging (Phase 6), and live WooCommerce staging verification (Phase 5B) remain pending.

---

## 1. Overall Architecture

MerchantOp acts as a single-tenant, read-only security and protocol boundary in front of one WooCommerce REST API v3 store. It exposes two controlled interfaces backed by a **single shared domain service layer**:
1. **MCP Interface (`/mcp`)**: Streamable HTTP (`mcp>=2.2.0` `MCPServer`) for AI agents and Agent Studio.
2. **Controlled Verification API (`/api/*`) & Dashboard (`Next.js`)**: Human-facing read-only verification UI using server-side Next.js Server Components/Actions that call the FastAPI bridge over a private server-to-server channel.

```mermaid
flowchart LR
    subgraph ExternalClients["External Clients"]
        Agent["AI Agent / Agent Studio"]
        Browser["Merchant Operator Browser"]
    end

    subgraph MerchantOpHost["MerchantOp Self-Hosted Deployment"]
        subgraph FrontendContainer["Frontend (Next.js App Router :3000)"]
            UI["Server Components & Actions\n(No WooCommerce Secrets)"]
        end

        subgraph BackendContainer["Backend (FastAPI + MCPServer :8000)"]
            ASGI["Pure ASGI Middleware\n(Correlation ID + Rate Limit + Safe Logging)"]
            Auth["Auth Guard\n(MCP Bearer Token / Internal API Key)"]
            MCP["MCPServer Streamable HTTP (/mcp)\n5 Read-Only Tools"]
            REST["Controlled REST Bridge (/api/*)\n+ /health & /ready"]
            Services["Shared Domain Services\n(OrderService, ProductService)"]
            Models["Pydantic Normalization Models\n(extra='ignore', PII Stripped)"]
            WCClient["WooCommerceClient\n(Pooled httpx.AsyncClient, GET-only, Retry)"]
        end
    end

    Woo["WooCommerce Store\n(/wp-json/wc/v3/*)"]

    Agent -- "Streamable HTTP + Bearer Auth\nPOST/GET/DELETE /mcp" --> ASGI
    Browser -- "HTTPS / UI Auth" --> UI
    UI -- "Server-side HTTP + Internal Key\nGET /api/*, /health, /ready" --> ASGI

    ASGI --> Auth
    Auth --> MCP
    Auth --> REST
    MCP --> Services
    REST --> Services
    Services --> Models
    Services --> WCClient
    WCClient -- "HTTPS GET + Basic Auth\n(Server-side Env Secrets)" --> Woo
```

---

## 2. Component Responsibilities

### 2.1 Merchant-Facing Frontend (`frontend/`)
- **Stack:** Next.js App Router (React 19, TypeScript strict mode, Tailwind CSS).
- **Responsibilities:**
  - Authenticate operators via built-in signed HTTP-only session cookies (`POST /api/auth/login`, `POST /api/auth/logout`, server-configured `v1$scrypt` password hash, expiry, `Secure` in production, `SameSite=Lax`, CSRF Origin verification; reverse-proxy Basic/SSO documented as an alternative in `ADR-002` / `ADR-008`).
  - Render operational health (`/health`, `/ready`), connection diagnostics, order list/detail, product search/detail, low-stock intelligence, MCP tool registry reference (`/mcp-tools`), and security status (`/security`).
  - Execute all backend calls strictly on the Node.js server (`src/lib/api.ts`) using `BACKEND_URL` and server-side internal auth headers (`MERCHANTOP_INTERNAL_API_KEY`).
- **Explicit Prohibitions:** No `NEXT_PUBLIC_*` secrets, no browser calls to `/mcp`, no browser calls to WooCommerce, no `localStorage`/`sessionStorage` credentials, no plaintext password persistence, no `dangerouslySetInnerHTML` on upstream strings.

### 2.2 FastAPI Application & ASGI Pipeline (`backend/app/main.py`)
- **Middleware Stack (Pure ASGI — replacing `BaseHTTPMiddleware`):**
  1. **Correlation ID & Structured Logging Middleware:** Assigns/propagates `X-Request-ID`, records JSON logs (`time`, `level`, `request_id`, `path`, `method`, `status`, `duration_s`) for both `/mcp` and `/api/*`, and never logs headers, query strings containing secrets, or bodies.
  2. **Rate-Limiting Middleware (`ADR-002` / `threat-model.md`):** Sliding-window per-client throttling across `/mcp` and `/api/*`, while keeping `/health` and `/ready` exempt from throttling. Periodically evicts stale client keys to bound memory.
- **Probes:**
  - `GET /health`: Unauthenticated liveness probe returning `200 {"status": "ok"}`.
  - `GET /ready`: Readiness probe verifying `WooCommerce` configuration presence/validity (URL scheme + credentials configured) without making an external network call on every probe, returning `200 {"status": "ready"}` or `503 {"status": "not_ready", "reason": "..."}`.
- **Exception Handlers:** Maps every `WooCommerceError` subclass and FastAPI/Pydantic validation error to deterministic, sanitized HTTP JSON responses (`docs/api/error-taxonomy.md`).

### 2.3 Authentication & Authorization Layer (`ADR-002`)
- **MCP Protection:** Bearer token validation (`MERCHANTOP_MCP_API_KEY`) on `/mcp` using constant-time `hmac.compare_digest`.
- **Internal REST Bridge Protection:** Shared server-to-server token (`MERCHANTOP_INTERNAL_API_KEY`) on `/api/*` between Next.js server and FastAPI.
- **Host Header Protection:** Configures `MCPServer.streamable_http_app(..., transport_security=TransportSecuritySettings(...))` from `MERCHANTOP_ALLOWED_HOSTS` and `MERCHANTOP_ALLOWED_ORIGINS` (`ADR-004`).

### 2.4 MCP Interface (`backend/app/mcp/`)
- **Transport:** Official MCP Python SDK (`mcp>=2.2.0`) `MCPServer("MerchantOp")` mounted at `"/"` with `streamable_http_path="/mcp"` so the exact endpoint is `/mcp` (`ADR-004`).
- **Tools:** Exactly five tools (`list_orders`, `get_order`, `search_products`, `get_product`, `low_stock_products`), decorated with `ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)`.
- **Behavior:** Validates arguments via Pydantic `StrictInt` / `Field` constraints, delegates to `OrderService` / `ProductService`, returns typed Pydantic outputs (`structuredContent` + JSON text), and raises `ToolError(safe_error_message(exc))` so failures propagate as `CallToolResult(isError=True)` (`ADR-005`).

### 2.5 Controlled REST Bridge (`backend/app/api/router.py`)
- Exposes explicit read-only `GET` endpoints for the Next.js UI:
  - `GET /api/orders`
  - `GET /api/orders/{order_id}`
  - `GET /api/products`
  - `GET /api/products/low-stock`
  - `GET /api/products/{product_id}`
- Enforces identical FastAPI `Query` / `Path` validation bounds as the MCP tool layer (`ADR-005`).
- No generic `/api/{path}` proxy exists.

### 2.6 Domain / Service Layer & Models (`backend/app/services/`, `backend/app/models/`)
- **Single Source of Truth:** Both MCP tools and `/api/*` call `OrderService` and `ProductService`.
- **PII Stripping & Normalization:** `OrderSummary`, `Order`, `OrderLineItem`, `ProductSummary`, `Product`, and `PaginatedResponse[T]` use `ConfigDict(extra="ignore")` to drop `billing`, `shipping`, customer `email`/`phone`, `meta_data`, and payment tokens.
- **Malformed Upstream Protection:** Service normalization validates upstream dict shapes and converts Pydantic `ValidationError` into `InvalidResponseError` so corrupt upstream payloads never leak tracebacks or cause HTTP 500.

### 2.7 WooCommerce Integration Layer (`backend/app/clients/woocommerce.py`)
- **Lifecycle:** Uses a shared `httpx.AsyncClient` managed by FastAPI `lifespan` (connection pooling across requests, cleanly closed on shutdown), with optional injected `httpx.AsyncClient` override for tests.
- **Security Controls:**
  - `GET`-only invariant (`method.upper() != "GET"` raises `ValueError`).
  - Relative allowlisted paths only (`orders`, `orders/{id}`, `products`, `products/{id}`).
  - Strict `urlparse` HTTPS enforcement: rejects non-HTTPS URLs except explicit `http` when `hostname in {"localhost", "127.0.0.1", "::1"}` (preventing `http://localhost.evil.com`).
  - `follow_redirects=False` so credentials are never forwarded across unexpected cross-origin redirects; any `3xx` response raises an actionable `ConfigurationError` (`503`) instructing the operator to configure the canonical WooCommerce URL (`ADR-006`).
  - Basic Auth computed solely from server-side `Settings`; never logged or placed in exceptions.
- **Resilience:** Bounded timeout (`WOOCOMMERCE_TIMEOUT_SECONDS`), bounded retries (`WOOCOMMERCE_MAX_RETRIES`) with exponential backoff + jitter on safe transient `GET` failures (`TimeoutException`, `ConnectError`, `5xx`, `429` honoring `Retry-After`), and parsing of `X-WP-Total` / `X-WP-TotalPages` headers.

### 2.8 Configuration & Secret Management (`backend/app/config.py`, `ADR-003`)
- Loaded via `pydantic-settings` with deterministic `.env` resolution (supporting `backend/.env` and working-directory `.env`, overridden by OS/Docker environment variables).
- Missing WooCommerce credentials do not crash process startup (allowing `/health` to report live), instead causing `/ready` to return `503` and data operations to raise sanitized `ConfigurationError` (`503` / MCP `isError=True`).

---

## 3. Request Lifecycle & Lifespan

1. **Startup:** FastAPI `lifespan` initializes the shared pooled `httpx.AsyncClient` and enters `mcp_asgi_app.router.lifespan_context` (starting FastMCP's `StreamableHTTPSessionManager` task group).
2. **Incoming Request:** Passes through Correlation/Logging ASGI middleware -> Rate-Limit ASGI middleware -> FastAPI router or root-mounted `mcp_asgi_app`.
3. **Authentication & Validation:** Bearer/internal token verified -> Host/Origin validated (on `/mcp`) -> Pydantic validates inputs.
4. **Execution:** Service fetches via pooled `WooCommerceClient` -> normalizes & strips PII -> returns typed model.
5. **Shutdown:** `lifespan` exits `mcp_asgi_app` session manager cleanly and `await shared_http_client.aclose()`.

---

## 4. Deployment Topology (Stage A)

```text
Internet / Corporate LAN
   |
   v
Reverse Proxy / TLS Terminator (Caddy / Nginx / Traefik)
   |-- https://<host>/          --> Frontend Container (:3000)
   |-- https://<host>/mcp       --> Backend Container  (:8000/mcp)
   '-- (Internal Docker Network: http://backend:8000/api/*)
```

- **Backend Container:** Non-root Python 3.12 image running single-worker Uvicorn (`--workers 1`) while rate limiting is process-local.
- **Frontend Container:** Non-root Node.js image running Next.js production server (`next start`), reaching backend internally via `BACKEND_URL=http://backend:8000`.
- **Docker Compose:** `backend` and `frontend` services on a bridge network; `frontend` does not receive WooCommerce credentials, and `backend` is the only container making outbound HTTPS calls to WooCommerce.

---

## 5. Failure Handling & Extensibility Strategy

- **Failure Handling:** Every expected failure mode (missing config, bad auth, forbidden, not found, upstream 429/5xx, timeout, connection drop, malformed JSON/schema, invalid client input) maps cleanly in `docs/api/error-taxonomy.md`.
- **Extensibility (Deferred Beyond Stage A):**
  - Service interfaces depend on typed domain outputs rather than raw WooCommerce dicts, allowing a future connector protocol/adapter if a second commerce platform (e.g., Shopify) is justified by real demand.
  - Multi-tenancy (Stage B) is explicitly deferred (`ADR-001`) until persistent DB, KMS vault, and tenant isolation requirements are approved.
