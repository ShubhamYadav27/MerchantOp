# MerchantOp

**Read-only WooCommerce operations through a secure Model Context Protocol (MCP) connector and verification dashboard.**

MerchantOp is an independent, self-hosted, single-merchant gateway that sits between AI/MCP clients, an operator dashboard, and a merchant's WooCommerce REST API v3 store. It solves the recurring risks of handing AI agents or browser UIs direct WooCommerce credentials by enforcing a strictly read-only (`GET`-only) integration boundary, typed schema normalization with customer PII stripping, fail-closed authentication, rate limiting, and sanitized error reporting.

Intended users:
- **Merchant Operators:** Inspect orders, catalog inventory, low-stock items, and live connector diagnostics through a protected Next.js dashboard without exposing store keys to browser code.
- **AI / MCP Developers:** Connect MCP-compatible clients (such as Agent Studio or custom MCP SDK clients) over Streamable HTTP (`/mcp`) to discover and call five deterministic, read-only commerce tools.
- **Self-Hosted Engineers:** Deploy an isolated, single-store instance with server-side secrets, request correlation logs, and clear operational probes (`/health`, `/ready`).

---

## Key Features

### Implemented (Phases 1–4 and Phase 5A)
- **MCP Server over Streamable HTTP (`/mcp`):** Built on the official Python MCP SDK (`mcp>=2.2.0` `MCPServer`) exposing `POST`, `GET`, and `DELETE` at canonical `/mcp` (no legacy `/sse`, no WebSockets, no `/mcp/mcp`).
- **Exact Five Read-Only MCP Tools:** `list_orders`, `get_order`, `search_products`, `get_product`, and `low_stock_products`, all annotated with `readOnlyHint=true`, `destructiveHint=false`, `idempotentHint=true`, `openWorldHint=true`, strict Pydantic `inputSchema`, typed `outputSchema`/`structuredContent`, and `ToolError` (`isError=true`).
- **WooCommerce Order & Product Retrieval:** Normalized Pydantic models strip customer emails, phone numbers, physical addresses, IP addresses, raw HTML product descriptions, and unmodeled metadata via `ConfigDict(extra="ignore")`.
- **Bounded Low-Stock Discovery:** Scans up to 5 catalog pages (`per_page=50`, maximum 250 top-level products) with inclusive `stock_quantity <= threshold` comparison (`0..100`, default `5`), finite numeric stock handling (`int | float | None`), and explicit `scanned_items`, `scanned_pages`, and `truncated` metadata.
- **Controlled Backend REST Bridge (`/api/*`):** FastAPI endpoints sharing the exact same `OrderService` and `ProductService` layer as the MCP server, plus `/health` (liveness) and `/ready` (local configuration readiness).
- **Protected Verification Dashboard (`frontend/`):** Next.js 16 App Router UI with `v1$scrypt` + HMAC-SHA256 signed `HttpOnly` session cookies, Origin-checked CSRF guards, server-side connection diagnostics, and strict TypeScript types without client-side secrets.
- **Pure-ASGI Security Pipeline:** Outermost-to-innermost middleware enforcing validated `X-Request-ID` correlation, secret-redacted JSON access logs, sliding-window rate limiting with stale-bucket cleanup and `MERCHANTOP_TRUSTED_PROXIES` CIDR rules, fail-closed Bearer auth on `/mcp`, and `X-Internal-API-Key` auth on `/api/*`.
- **HTTPX Connection Pooling & Resilience:** Lifespan-managed shared `httpx.AsyncClient` with explicit connect/read timeouts, `follow_redirects=False` (`3xx` raises `ConfigurationError`), bounded transient `GET` retries (`0..5`), capped `Retry-After`, and sanitized error mapping.
- **Secret & Configuration Flexibility:** CWD-independent `backend/.env` loading, OS environment precedence, optional `*_FILE` secret file loading, and offline-isolated live test opt-in (`WOOCOMMERCE_LIVE_TEST="1"`).
- **Automated Offline Test & Static Verification:** Deterministic backend tests (mocked via `respx`) and frontend Vitest/React Testing Library tests, plus `ruff`, `black`, `mypy --strict`, `eslint`, `tsc --noEmit`, and `next build`.

### Planned / Not Yet Implemented or Verified
- **Live WooCommerce Integration (Phase 5B — NOT VERIFIED):** No live or staging WooCommerce store has been contacted yet; live verification requires an authorized store and merchant credentials.
- **Agent Skill Packaging (Phase 6 — Not Started):** Standalone reusable skill bundle and packaging docs (`DIST-01`).
- **Container & CI Productionization (Phase 7 — Not Started):** Multi-stage non-root Dockerfiles, hardened Docker Compose networking/secrets (`OPS-01`, `OPS-02`), and GitHub Actions CI (`OPS-03`).

---

## Architecture Overview

Browser clients never connect directly to `/mcp` or WooCommerce. Both the MCP endpoint and the Next.js server-side bridge delegate to the same `OrderService` and `ProductService` layer inside FastAPI.

```mermaid
flowchart LR
    subgraph Clients["External Clients"]
        MCPClient["MCP Client / Agent Studio"]
        Browser["Operator Browser"]
    end

    subgraph Frontend["Next.js App Router (:3000)"]
        UI["Pages, Server Components & /api/* Route Handlers\n(Signed HttpOnly Cookie Session + CSRF)"]
    end

    subgraph Backend["FastAPI + MCPServer (:8000)"]
        Middleware["Pure-ASGI Pipeline:\nCorrelationLogging -> RateLimit -> Auth"]
        Probes["GET /health & GET /ready\n(Unauthenticated Probes)"]
        MCPApp["MCPServer Streamable HTTP (/mcp)\n5 Read-Only Tools + TransportSecuritySettings"]
        APIRouter["Controlled REST Router (/api/*)"]
        Services["Domain Services\n(OrderService, ProductService)"]
        Models["Pydantic Models\n(extra='ignore', PII Stripped)"]
        WCClient["WooCommerceClient\n(Shared httpx.AsyncClient, GET-only, Retry)"]
    end

    Woo["WooCommerce Store\n(/wp-json/wc/v3/*)"]

    MCPClient -- "Streamable HTTP + Bearer Auth\nPOST / GET / DELETE /mcp" --> Middleware
    Browser -- "HTTPS / Cookie Session + CSRF" --> UI
    UI -- "Server-side HTTP + X-Internal-API-Key\nGET /api/*" --> Middleware
    UI -. "Server-side Probes\n/health, /ready, /mcp 401 check" .-> Middleware

    Middleware --> Probes
    Middleware --> MCPApp
    Middleware --> APIRouter
    MCPApp --> Services
    APIRouter --> Services
    Services --> Models
    Services --> WCClient
    WCClient -- "HTTPS GET + Basic Auth\n(follow_redirects=False)" --> Woo
```

---

## Technology Stack

| Layer | Verified Technologies & Roles |
| :--- | :--- |
| **Backend Runtime** | Python `>=3.12`, FastAPI `>=0.110.0`, Uvicorn `>=0.29.0` |
| **MCP Protocol** | Official Python MCP SDK (`mcp>=2.2.0`, `MCPServer`, `TransportSecuritySettings`) over Streamable HTTP |
| **Validation & HTTP** | Pydantic `>=2.7.0`, pydantic-settings `>=2.2.0`, HTTPX `>=0.27.0` |
| **Frontend UI** | Next.js `16.3.8` (App Router), React `19.2.8`, TypeScript `^5` (`strict`, `noImplicitAny`), Tailwind CSS `^4` |
| **Backend Quality** | `pytest >=8.1.1`, `pytest-asyncio >=0.23.6`, `respx >=0.21.1`, `ruff >=0.3.5`, `black >=24.3.0`, `mypy >=1.9.0` (`strict = true`) |
| **Frontend Quality** | `vitest ^4.1.12`, `@testing-library/react ^16.3.3`, `jsdom ^26.1.0`, `eslint ^9` (`eslint-config-next`), TypeScript `tsc --noEmit` |

---

## Repository Structure

```text
MerchantOp/
├── .env.example                       # Combined reference environment template (safe placeholders)
├── .gitignore                         # Excludes .env, secrets, node_modules, .next, .venv, caches
├── README.md                          # Project overview, setup, API/MCP reference, and status
├── docker-compose.yml                 # Minimal local Compose definition (see limitations)
├── backend/
│   ├── .env.example                   # Backend configuration template
│   ├── README.md                      # Backend status and architecture notes
│   ├── pyproject.toml                 # Dependencies, pytest (-m 'not live'), ruff, black, mypy config
│   ├── app/
│   │   ├── main.py                    # FastAPI factory, lifespan HTTPX/MCP management, error handlers, /mcp route
│   │   ├── config.py                  # Settings, *_FILE resolution, validate_store_url(), readiness check
│   │   ├── exceptions.py              # WooCommerceError hierarchy
│   │   ├── api/router.py              # Controlled /api/* GET endpoints
│   │   ├── clients/woocommerce.py     # Pooled GET-only WooCommerce client, retries, header pagination
│   │   ├── mcp/
│   │   │   ├── server.py              # MCPServer("MerchantOp") initialization
│   │   │   ├── tools.py               # Exact 5 MCP tool registrations and annotations
│   │   │   └── schemas.py             # safe_error_message() mapping for MCP ToolError
│   │   ├── models/                    # Order, Product, and PaginatedResponse / LowStockResponse schemas
│   │   ├── security/                  # Pure-ASGI CorrelationLogging, RateLimit, and Auth middlewares
│   │   └── services/                  # OrderService and ProductService business logic & normalization
│   └── tests/                         # Offline unit, ASGI integration, MCP protocol, and opt-in live tests
├── frontend/
│   ├── .env.example                   # Frontend server-only environment template
│   ├── package.json                   # Next.js 16 / React 19 / Vitest scripts and dependencies
│   ├── scripts/hash-password.mjs      # Generates v1$scrypt password hashes for dashboard auth
│   └── src/
│       ├── proxy.ts                   # Next.js 16 request proxy enforcing session cookies on routes/API
│       ├── app/                       # App Router pages (/login, /, /orders, /products, /mcp-tools, /security) & API routes
│       ├── components/                # Navbar, DiagnosticsPanel, LoginForm, ErrorBanner, LoadingSkeleton
│       ├── lib/                       # Server-only backend bridge, HMAC session signing, CSRF, login rate limiter, CIDR parsing
│       └── __tests__/                 # Vitest + React Testing Library suites
└── docs/
    ├── architecture.md                # High-level architecture summary
    ├── architecture/                  # System design, data flows, and ADRs (ADR-001 through ADR-010)
    ├── api/                           # Canonical MCP contract and error taxonomy
    ├── deployment/self-hosted.md      # Self-hosted deployment topology and Phase 7 target notes
    ├── product/PRD.md                 # Stage A product requirements baseline
    ├── roadmap/implementation-backlog.md
    ├── security/threat-model.md       # STRIDE threat evaluation (T-01 through T-12)
    ├── testing/                       # Testing strategy and WooCommerce staging setup guide
    ├── agent-studio.md                # MCP client / Agent Studio connectivity notes
    ├── frontend.md                    # Frontend architecture and route notes
    ├── mcp-tools.md                   # MCP tool reference
    ├── security.md                    # Implemented security controls
    └── testing.md                     # Testing summary and commands
```

---

## Quick Start (Local Development — Windows PowerShell)

### Prerequisites
- **Python `>= 3.12`** (verified via `backend/pyproject.toml`)
- **Node.js `>= 20`** (compatible with Next.js `16.3.8` and `@types/node ^20`; tested locally on Node.js `v24.11.0`)
- An accessible WooCommerce REST API v3 store with **Read-only** API credentials (`WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`) if testing real store calls; otherwise the backend still boots `/health` and reports `503` on `/ready`.

### 1. Backend Setup

```powershell
cd C:\MerchantOp\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
```

Generate high-entropy tokens for `backend/.env`:

```powershell
# Run once for MERCHANTOP_MCP_API_KEY and once for MERCHANTOP_INTERNAL_API_KEY
python -c "import secrets; print(secrets.token_hex(32))"
```

Populate `backend/.env` with your local `MERCHANTOP_MCP_API_KEY`, `MERCHANTOP_INTERNAL_API_KEY`, and (when ready) `WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, and `WOOCOMMERCE_CONSUMER_SECRET`.

Start the backend (`--workers 1` is required because rate limiting is process-local):

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

### 2. Frontend Setup

In a second PowerShell terminal:

```powershell
cd C:\MerchantOp\frontend
npm install
Copy-Item .env.example .env
node scripts/hash-password.mjs
python -c "import secrets; print(secrets.token_hex(32))"
```

Update `frontend/.env` with:
- `BACKEND_URL=http://127.0.0.1:8000`
- `MERCHANTOP_INTERNAL_API_KEY=<exact same key as backend/.env>`
- `MERCHANTOP_ADMIN_PASSWORD_HASH=<v1$scrypt$... output from hash-password.mjs>`
- `MERCHANTOP_SESSION_SECRET=<32+ char secret from secrets.token_hex(32)>`
- `MERCHANTOP_COOKIE_SECURE=false` *(strictly for local `http://localhost` development; omit or set `true` behind HTTPS)*

Start the frontend:

```powershell
npm run dev
```

### 3. Verify Local Startup & Endpoints

```powershell
# Liveness (always 200 when backend process is up)
Invoke-RestMethod -Uri http://127.0.0.1:8000/health

# Configuration readiness (200 only when WooCommerce URL/keys + MCP/Internal keys are valid; 503 otherwise)
Invoke-RestMethod -Uri http://127.0.0.1:8000/ready
```

- **Dashboard:** Open `http://localhost:3000/login` and sign in with your configured admin password.
- **MCP Endpoint:** `http://127.0.0.1:8000/mcp` (Streamable HTTP; requires `Authorization: Bearer <MERCHANTOP_MCP_API_KEY>`).

### Local Development vs. Docker Deployment

The repository's current `docker-compose.yml` is a minimal development definition (`uvicorn ... --reload` and `npm run dev`) that forwards only `WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, and `WOOCOMMERCE_CONSUMER_SECRET` to `backend` and defines no `environment:` keys for `frontend` or `MERCHANTOP_*` secrets. Production `backend/Dockerfile`, `frontend/Dockerfile`, non-root container builds, and full Compose secret wiring are planned for **Phase 7**. Use the local PowerShell workflow above (`backend/.env` and `frontend/.env`) for current development and testing.

---

## MCP Tools Reference

MerchantOp registers **exactly five read-only tools** on `MCPServer("MerchantOp")` at `/mcp`. Every tool exposes:
- `annotations`: `{"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": true}`
- Strict Pydantic input validation (`StrictInt`, `StrictStr`, trimmed non-empty string filters where empty/whitespace-only values fail)
- Typed Pydantic `outputSchema` and `structuredContent`
- Sanitized `CallToolResult(isError=True)` via `ToolError` on domain/upstream/validation faults
- Strict read-only `GET` execution against allowlisted WooCommerce endpoints

### 1. `list_orders`
- **Purpose:** Retrieve paginated, PII-stripped order summaries with optional status and text filtering.
- **Parameters:**
  - `page` (`StrictInt`, default `1`, `ge=1`)
  - `per_page` (`StrictInt`, default `10`, `ge=1, le=50`)
  - `status` (`StrictStr | None`, default `None`, trimmed, `min_length=1, max_length=50`, regex `^[a-z0-9_-]+$`)
  - `search` (`StrictStr | None`, default `None`, trimmed, `min_length=1, max_length=100`)
- **Output Shape (`PaginatedResponse[OrderSummary]`):**
  - `items`: list of `{id, status, currency, total, date_created, line_items_count}`
  - `page`, `per_page`, `total_items`, `total_pages`
- **Errors:** Rejects booleans/floats/numeric strings for `StrictInt`, blank/invalid `status` or `search`, or `per_page > 50`; upstream failures return sanitized `ToolError`.

### 2. `get_order`
- **Purpose:** Retrieve detailed, PII-stripped information and line items for a single order.
- **Parameters:**
  - `order_id` (`StrictInt`, required, `gt=0`)
- **Output Shape (`Order`):**
  - `id`, `status`, `currency`, `total`, `date_created`, `date_modified`, `payment_method`, `payment_method_title`, `customer_id`, `line_items` (`[{product_id, name, quantity, total}]`), `line_items_count` (computed sum of item quantities)
- **Errors:** Rejects `order_id <= 0`, booleans, floats, or numeric strings; WooCommerce 404 returns `"The requested merchant resource was not found."` with `isError=True`.

### 3. `search_products`
- **Purpose:** Search or list products in the WooCommerce catalog with optional text filtering and pagination.
- **Parameters:**
  - `search` (`StrictStr | None`, default `None`, trimmed, `min_length=1, max_length=100`)
  - `page` (`StrictInt`, default `1`, `ge=1`)
  - `per_page` (`StrictInt`, default `10`, `ge=1, le=50`)
- **Output Shape (`PaginatedResponse[ProductSummary]`):**
  - `items`: list of `{id, name, sku, price, stock_status, stock_quantity (int | float | None), status}`
  - `page`, `per_page`, `total_items`, `total_pages`
- **Errors:** Rejects blank/oversized `search` strings and out-of-range pagination; upstream errors return sanitized `ToolError`.

### 4. `get_product`
- **Purpose:** Retrieve normalized pricing, stock-management flags, and stock quantity for a single product.
- **Parameters:**
  - `product_id` (`StrictInt`, required, `gt=0`)
- **Output Shape (`Product`):**
  - `id`, `name`, `sku`, `price`, `regular_price`, `sale_price`, `manage_stock`, `stock_status`, `stock_quantity` (`int | float | None`), `status`, `date_created`, `date_modified` *(raw HTML `description` is excluded)*
- **Errors:** Rejects non-positive/non-`StrictInt` IDs; upstream 404/auth/network errors return sanitized `ToolError`.

### 5. `low_stock_products`
- **Purpose:** Find managed-stock top-level products whose finite numeric stock quantity is **at or below (`<=`)** the threshold across a bounded catalog scan.
- **Parameters:**
  - `threshold` (`StrictInt`, default `5`, `ge=0, le=100`)
- **Output Shape (`LowStockResponse[ProductSummary]`):**
  - `items`: matching `ProductSummary` objects
  - `page` (`1`), `per_page` (`50`), `total_items`, `total_pages`, `scanned_items`, `scanned_pages`, `truncated` (`bool`)
- **Behavior & Boundaries:** Scans up to 5 pages (`250` items max), ignores `manage_stock=false`, `type="variation"`, `null`, booleans, `NaN`, and `±Infinity`, accepts finite `int`/`float`/numeric strings, sets `truncated=true` when more catalog pages remain beyond page 5, and fails fast if a mid-scan upstream page request fails.

See [docs/api/mcp-contract.md](docs/api/mcp-contract.md) for full JSON examples.

---

## API Reference

### Backend Endpoints (`backend/app/main.py` & `backend/app/api/router.py`)

| Method | Path | Purpose | Authentication | Rate Limit | Request / Response Behavior |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `GET` | `/health` | Process liveness probe | None | Exempt | Returns `200 {"status": "ok"}`. |
| `GET` | `/ready` | Local config readiness probe | None | Exempt | Checks store URL, WooCommerce keys, MCP key, internal key, and `*_FILE` errors without external calls. Returns `200 {"status": "ready", "reason": null}` or `503 {"status": "not_ready", "reason": "..."}`. |
| `GET` | `/api/orders` | Paginated order summaries | `X-Internal-API-Key` | Enforced | Query: `page >= 1`, `per_page 1..50`, `status (1..50)`, `search (<=100)`. Returns `PaginatedResponse[OrderSummary]`. |
| `GET` | `/api/orders/{order_id}` | Single normalized order | `X-Internal-API-Key` | Enforced | Path: `order_id > 0`. Returns `Order`. |
| `GET` | `/api/products` | Paginated product search/list | `X-Internal-API-Key` | Enforced | Query: `query (<=100)`, `page >= 1`, `per_page 1..50`. Returns `PaginatedResponse[ProductSummary]`. |
| `GET` | `/api/products/low-stock` | Bounded low-stock scan | `X-Internal-API-Key` | Enforced | Query: `threshold 0..100` (default `5`). Returns `LowStockResponse[ProductSummary]`. |
| `GET` | `/api/products/{product_id}` | Single normalized product | `X-Internal-API-Key` | Enforced | Path: `product_id > 0`. Returns `Product`. |
| `POST`, `GET`, `DELETE` | `/mcp` | MCP Streamable HTTP transport | `Authorization: Bearer` | Enforced | Enforces Bearer auth, `Host`/`Origin` `TransportSecuritySettings`, and exposes the 5 MCP tools. Legacy `/mcp/mcp` and `/sse` return `404`. |

**Health vs. Readiness Distinction:** `/health` confirms only that FastAPI is up; `/ready` validates configuration completeness locally (making zero outbound WooCommerce HTTP requests). Live WooCommerce reachability is exercised by `/api/*` and `/mcp` tool calls.

### Frontend Routes & API Endpoints (`frontend/src/app/`)
- **Protected Dashboard Pages (require valid `merchantop_session` cookie; redirect to `/login` otherwise):** `/`, `/orders`, `/orders/[id]`, `/products`, `/products/[id]`, `/products/low-stock`, `/mcp-tools`, `/security`.
- **Authentication & Diagnostics Route Handlers:**
  - `POST /api/auth/login` — CSRF-checked same-origin JSON login (`{ password }`), bounded by an in-process failed-login limiter (5 attempts / 15 min), sets `merchantop_session` cookie.
  - `POST /api/auth/logout` — CSRF-checked same-origin logout clearing `merchantop_session`.
  - `GET /api/diagnostics` — Session-protected server-side connectivity check probing `/health`, `/ready`, `/api/orders?page=1&per_page=1`, and `POST /mcp` (`401` reachability probe).

See [docs/api/error-taxonomy.md](docs/api/error-taxonomy.md) for exact HTTP status and JSON error code mappings.

---

## Security Model

- **Fail-Closed MCP Bearer Auth:** Every `/mcp` request validates `Authorization: Bearer` in constant time (`hmac.compare_digest`) against `MERCHANTOP_MCP_API_KEY` and optional `MERCHANTOP_MCP_API_KEY_SECONDARY` (zero-downtime key rotation). Unset keys fail closed (`401`); `Mcp-Session-Id` alone never grants access. `TransportSecuritySettings` enforces `MERCHANTOP_MCP_ALLOWED_HOSTS` and `MERCHANTOP_MCP_ALLOWED_ORIGINS` (wildcards rejected).
- **Internal API Key Isolation:** `/api/*` requires `X-Internal-API-Key` matching `MERCHANTOP_INTERNAL_API_KEY` (`hmac.compare_digest`). Next.js reads it exclusively server-side (`import "server-only"`) and never places secrets in `NEXT_PUBLIC_*`.
- **Dashboard Session, Cookie & CSRF Protections:** Operator passwords are verified against `MERCHANTOP_ADMIN_PASSWORD_HASH` (`v1$scrypt$16384$8$1$...`) via `crypto.scryptSync` + `timingSafeEqual`. Sessions use HMAC-SHA256 signed `merchantop_session` cookies (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` in production, `MERCHANTOP_SESSION_SECRET_SECONDARY` rotation). `POST /api/auth/login` and `POST /api/auth/logout` enforce same-origin checks (`Origin` vs validated `Host` or canonical `MERCHANTOP_PUBLIC_ORIGIN`), never trusting `X-Forwarded-Host` or `X-Forwarded-Proto` (`MERCHANTOP_TRUST_PROXY_HEADERS=true` fails closed unless both `MERCHANTOP_PUBLIC_ORIGIN` and `MERCHANTOP_TRUSTED_PROXIES` are valid).
- **Rate Limiting & Trusted Proxies:** Backend `RateLimitMiddleware` applies a sliding window with stale bucket pruning across `/mcp` and `/api/*`. `X-Forwarded-For` is ignored unless the socket peer matches `MERCHANTOP_TRUSTED_PROXIES` CIDRs (in which case the right-most untrusted hop is used). Frontend failed-login throttling ignores `X-Forwarded-For` when the runtime lacks an authenticated TCP peer IP (`NextRequest` falls back to a canonical bucket).
- **Request Correlation & Redacted JSON Logging:** `CorrelationLoggingMiddleware` validates inbound `X-Request-ID` (`^[A-Za-z0-9._-]{1,64}$`) or generates a UUIDv4, propagates `X-Request-ID` on every response (including `401` and `429`), and emits structured JSON logs excluding credentials, `Authorization` headers, cookies, and raw payloads.
- **GET-Only WooCommerce Client, Redirects & TLS:** `WooCommerceClient` rejects any HTTP verb other than `GET`, blocks arbitrary `http://`/`..`/`?`/`#`/`@` paths, enforces `follow_redirects=False` (`3xx` raises `ConfigurationError` `503`), keeps TLS certificate verification enabled (`verify=True`), and loads credentials only from server env or `*_FILE` paths.

> **Security Limitation (`P5A-SEC-01` — URL Validation & SSRF Boundary):**
> `validate_store_url()` in `backend/app/config.py` enforces `https://` for remote stores (allowing `http://` strictly for exact hostnames `localhost`, `127.0.0.1`, and `::1`), rejects embedded `user:pass@` credentials, query strings, and fragments, and relies on `follow_redirects=False`. However, `validate_store_url()` performs **syntactic URL validation only**—it does **not** implement private-IP destination blocking or DNS-rebinding protection. MerchantOp does **not** claim complete SSRF protection against malicious DNS or internal-network targets. `WOOCOMMERCE_STORE_URL` is strictly an operator-controlled server setting (never supplied by MCP callers or browser users), and operators must configure **only trusted, operator-controlled store domains**.

---

## Testing

Default automated runs execute **100% offline** using `respx` HTTP mocks in Python and mocked `fetch` responses in Vitest. `@pytest.mark.live` is excluded by `backend/pyproject.toml` (`addopts = "-m 'not live'"`).

### Backend Commands (`C:\MerchantOp\backend`)

```powershell
# Default offline test suite (excludes @pytest.mark.live)
.\.venv\Scripts\python.exe -m pytest -v

# Collect opt-in live test safely without executing external HTTP calls
.\.venv\Scripts\python.exe -m pytest --collect-only -m live -q

# Static quality gates
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\black.exe --check .
.\.venv\Scripts\mypy.exe .
```

### Frontend Commands (`C:\MerchantOp\frontend`)

```powershell
npm run lint
npx tsc --noEmit
npm test
npm run build
```

### Verification Evidence Note
- **Live WooCommerce Integration:** **NOT VERIFIED** — no external staging or production WooCommerce store has been contacted.
- **Latest Recorded Phase 5A Baseline (`273d50a`):** Offline backend `pytest` recorded `176 passed, 1 deselected`, live collection recorded `1/177` collected (`176` deselected, `0` executed), `ruff check .` passed, `black --check .` reported `42` files unchanged, `mypy .` reported `42` source files clean, and frontend `vitest` recorded `20` passing tests. These counts document that specific historical Phase 5A check rather than a permanent guarantee.

See [docs/testing/strategy.md](docs/testing/strategy.md) and [docs/testing/woocommerce-staging-setup.md](docs/testing/woocommerce-staging-setup.md).

---

## Configuration Reference

All secrets belong strictly in gitignored local `.env` files (or mounted secret files via `*_FILE`)—never in `NEXT_PUBLIC_*` variables or tracked files. Root `.env.example` provides a combined template, while local execution reads `backend/.env` and `frontend/.env`.

### Backend (`backend/.env` — Template: `backend/.env.example`)

| Variable | Consumer | Required / Default | Secret | Purpose & Example Placeholder |
| :--- | :--- | :---: | :---: | :--- |
| `WOOCOMMERCE_STORE_URL` | Backend | Ready (`""`) | No | Canonical store base URL (`https://store.example` or local `http://127.0.0.1:8080`). |
| `WOOCOMMERCE_CONSUMER_KEY` | Backend | Ready (`""`) | **Yes** | WooCommerce REST API Read-only key (`ck_placeholder`). |
| `WOOCOMMERCE_CONSUMER_SECRET` | Backend | Ready (`""`) | **Yes** | WooCommerce REST API Read-only secret (`cs_placeholder`). |
| `WOOCOMMERCE_TIMEOUT_SECONDS` | Backend | Optional (`10`) | No | Per-attempt HTTP read timeout in seconds. |
| `WOOCOMMERCE_MAX_RETRIES` | Backend | Optional (`3`) | No | Bounded transient `GET` retry count (`0..5`). |
| `MERCHANTOP_RATE_LIMIT_REQUESTS` | Backend | Optional (`100`) | No | Sliding-window max requests per client IP. |
| `MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS` | Backend | Optional (`60`) | No | Sliding-window duration in seconds. |
| `MERCHANTOP_MCP_API_KEY` | Backend | Required for `/mcp` (`""`) | **Yes** | Primary Bearer token for `/mcp` (`<64-hex-token>`). |
| `MERCHANTOP_MCP_API_KEY_SECONDARY` | Backend | Optional (`""`) | **Yes** | Secondary Bearer token for zero-downtime key rotation. |
| `MERCHANTOP_INTERNAL_API_KEY` | Backend & Frontend | Required for `/api/*` (`""`) | **Yes** | Shared server-to-server `X-Internal-API-Key` (`<64-hex-token>`). |
| `MERCHANTOP_TRUSTED_PROXIES` | Backend | Optional (`""`) | No | Comma-separated proxy IPs/CIDRs trusted for right-to-left `X-Forwarded-For` parsing (`127.0.0.1/32`). |
| `MERCHANTOP_MCP_ALLOWED_HOSTS` | Backend | Required (`127.0.0.1:*,localhost:*,[::1]:*`) | No | Allowed `Host` headers for MCP DNS-rebinding protection (no wildcards). |
| `MERCHANTOP_MCP_ALLOWED_ORIGINS` | Backend | Required (`http://127.0.0.1:*,http://localhost:*,http://[::1]:*`) | No | Allowed `Origin` headers for MCP (`""` disables browser origins; no wildcards). |
| `*_FILE` overrides | Backend | Optional (`""`) | Path | `WOOCOMMERCE_CONSUMER_KEY_FILE`, `WOOCOMMERCE_CONSUMER_SECRET_FILE`, `MERCHANTOP_MCP_API_KEY_FILE`, `MERCHANTOP_MCP_API_KEY_SECONDARY_FILE`, `MERCHANTOP_INTERNAL_API_KEY_FILE` (direct env vars take precedence). |

### Frontend (`frontend/.env` — Template: `frontend/.env.example`)

| Variable | Consumer | Required / Default | Secret | Purpose & Example Placeholder |
| :--- | :--- | :---: | :---: | :--- |
| `BACKEND_URL` | Frontend Server | Yes (`http://127.0.0.1:8000`) | No | FastAPI URL called by Next.js server components and routes. |
| `MERCHANTOP_INTERNAL_API_KEY` | Frontend Server | Yes (`""`) | **Yes** | Matches backend `MERCHANTOP_INTERNAL_API_KEY` (`X-Internal-API-Key`). |
| `MERCHANTOP_ADMIN_PASSWORD_HASH` | Frontend Server | Yes (`""`) | **Yes** | `v1$scrypt$...` hash from `node scripts/hash-password.mjs`. |
| `MERCHANTOP_SESSION_SECRET` | Frontend Server | Yes (`""`, `>=32` chars) | **Yes** | Primary HMAC-SHA256 key signing `merchantop_session`. |
| `MERCHANTOP_SESSION_SECRET_SECONDARY` | Frontend Server | Optional (`""`) | **Yes** | Secondary verification key for session key rotation. |
| `MERCHANTOP_SESSION_TTL_SECONDS` | Frontend Server | Optional (`28800`) | No | Cookie TTL in seconds (`60..2592000`, default 8h). |
| `MERCHANTOP_COOKIE_SECURE` | Frontend Server | Optional (`true` in prod) | No | Set `false` strictly for local `http://localhost` development. |
| `MERCHANTOP_TRUST_PROXY_HEADERS` | Frontend Server | Optional (`false`) | No | Enables proxy-aware checks only when paired with both settings below. |
| `MERCHANTOP_TRUSTED_PROXIES` | Frontend Server | Required if trust enabled (`""`) | No | Comma-separated proxy IP/CIDR allowlist (`127.0.0.1/32`). |
| `MERCHANTOP_PUBLIC_ORIGIN` | Frontend Server | Required if trust enabled (`""`) | No | Canonical origin enforced on CSRF checks (`https://merchantop.example.com`). |

---

## Current Limitations

- **Live WooCommerce Integration Not Verified:** No staging or production WooCommerce store has been connected or verified; all automated runs rely on mocked HTTP responses.
- **No Staging Environment Yet:** A disposable WordPress + WooCommerce staging sandbox has not yet been provisioned.
- **Empty-Store Integration Caveat:** An empty WooCommerce store can satisfy basic live smoke assertions (`page == 1`, `scanned_pages <= 5`) without proving order normalization, PII removal, or low-stock filtering; seeded synthetic fixtures are required.
- **SSRF / DNS-Rebinding Limitation (`P5A-SEC-01`):** `validate_store_url()` validates URL syntax only and does not block private IP destinations or DNS rebinding; only trusted operator-controlled store URLs should be configured.
- **Docker Packaging Incomplete:** `backend/Dockerfile` and `frontend/Dockerfile` do not yet exist, and `docker-compose.yml` does not forward `MERCHANTOP_*` secrets or isolate frontend/backend networks (planned for Phase 7).
- **Process-Local Rate Limiters & Stateless Sessions:** Backend and frontend rate limiters are in-memory (`--workers 1` assumption); dashboard `merchantop_session` cookies are stateless until `exp` unless `MERCHANTOP_SESSION_SECRET` rotates; `NextRequest` cannot inspect raw TCP socket peers for login rate-limit IP extraction.
- **Bounded Pagination & Scan Caps:** List endpoints cap `per_page` at `50`; `low_stock_products` scans at most `5` pages (`250` top-level items, omitting variations and unmanaged stock).

---

## Roadmap

| Phase | Scope | Status |
| :--- | :--- | :--- |
| **Phases 1–4** | Core architecture, pure-ASGI security, WooCommerce client hardening, `/mcp` routing & contracts, Next.js auth/UI | **Complete** (`4ab678e`) |
| **Phase 5A** | Offline live-test isolation (`conftest.py` / `resolve_live_settings`) and staging documentation | **Complete** (`273d50a`) |
| **Phase 5B** | Authorized disposable WooCommerce staging verification & Phase 5 security gate | **Planned / Not Started** |
| **Phase 6** | Standalone Agent Skill specification & read-only package | **Not Started** |
| **Phase 7** | Multi-stage non-root Dockerfiles, hardened Docker Compose, and CI pipeline | **Not Started** |

---

## Contribution and License

- **Contributions:** Keep all WooCommerce client behavior strictly read-only (`GET`-only), preserve PII stripping and fail-closed defaults, never commit `.env` files or credentials, and verify backend (`pytest`, `ruff`, `black`, `mypy`) and frontend (`npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run build`) offline gates before proposing changes.
- **License:** **No `LICENSE` file is currently present in this repository.** All rights remain reserved unless an explicit license is added by the repository maintainer; do not assume open-source distribution or modification permissions that have not been granted.
