# Data Flow & Trust Boundaries — MerchantOp

**Document Status:** Stage A Baseline — Implemented Through Phase 5A (Phases 1–4 & 5A Complete; Live WooCommerce NOT VERIFIED; Phase 5B/6/7 Pending)

**Scope:** Stage A — Self-Hosted Single-Merchant Deployment

---

## 1. Trust Boundaries

MerchantOp enforces four strict trust boundaries:

| Boundary | Untrusted / External Side | Trusted / Internal Side | Enforced Controls |
| :--- | :--- | :--- | :--- |
| **TB-1: Agent -> MCP Edge** | AI Agent / MCP Client over Internet/LAN | MerchantOp FastAPI + MCPServer (`/mcp`) | TLS (at reverse proxy), `MERCHANTOP_MCP_API_KEY` Bearer auth, `TransportSecuritySettings` Host/Origin allowlist, ASGI rate limit, `StrictInt`/bounds validation |
| **TB-2: Browser -> Dashboard** | Merchant Operator Browser | Next.js Server (`:3000`) | Built-in signed HTTP-only session cookie (`Secure` in prod, `SameSite=Lax`, expiry, secret rotation) + CSRF Origin checks on `POST /api/auth/login` & `POST /api/auth/logout` (or reverse-proxy SSO option), zero `NEXT_PUBLIC_*` secrets, zero browser calls to `/mcp` or WooCommerce, XSS-safe rendering |
| **TB-3: Dashboard -> Backend API** | Next.js Server (`:3000`) | FastAPI `/api/*` (`:8000`) | Internal Docker/loopback network, `MERCHANTOP_INTERNAL_API_KEY` header, explicit allowlisted `/api/*` routes (no generic proxy), ASGI rate limit |
| **TB-4: Backend -> WooCommerce** | MerchantOp `WooCommerceClient` | External WooCommerce Store (`/wp-json/wc/v3`) | Server-side Basic Auth (`ck_`/`cs_`), `urlparse` HTTPS enforcement (strict localhost dev exception), `GET`-only, allowlisted relative paths, `follow_redirects=False`, timeouts/retries, Pydantic `extra="ignore"` ingestion filtering |

---

## 2. Merchant Connection & Startup Validation Flow

1. Operator populates server-side `.env` (or container environment) with `WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, `MERCHANTOP_MCP_API_KEY`, `MERCHANTOP_INTERNAL_API_KEY`, and `MERCHANTOP_ALLOWED_HOSTS`.
2. On boot, `Settings` loads environment values deterministically (OS env overrides `.env`) without printing or logging secret values.
3. FastAPI `lifespan` creates the shared `httpx.AsyncClient` and starts `StreamableHTTPSessionManager`.
4. **Startup Resilience:** Missing or invalid WooCommerce settings do **not** abort process boot:
   - `GET /health` returns `200 {"status": "ok"}` (liveness).
   - `GET /ready` checks configuration validity (`normalized_store_url`, HTTPS/localhost URL parse, non-empty credentials) and returns `503 {"status": "not_ready", "reason": "..."}` if unconfigured, or `200 {"status": "ready"}` when configured.
5. **WooCommerce Authentication Flow:** When a request invokes `WooCommerceClient`, Basic Auth is computed in memory as `Authorization: Basic base64(consumer_key:consumer_secret)` and attached solely to outbound `GET` requests to `<normalized_store_url>/<allowlisted_path>`. No credential value ever enters logs, exception strings, API responses, or MCP tool outputs.

---

## 3. MCP Client Request Flow (Streamable HTTP)

```mermaid
sequenceDiagram
    autonumber
    participant Agent as MCP Client / Agent Studio
    participant ASGI as ASGI Middleware (Request ID + Rate Limit)
    participant Auth as MCP Auth & Host Guard
    participant MCP as MCPServer (/mcp)
    participant Svc as OrderService / ProductService
    participant WC as WooCommerceClient (Pooled)
    participant Store as WooCommerce REST API

    Agent->>ASGI: POST /mcp (Authorization: Bearer <token>, Host: <allowed>, initialize)
    ASGI->>Auth: Check rate limit (pass)
    Auth->>Auth: Validate Bearer token + Host/Origin
    Auth->>MCP: Forward Streamable HTTP JSON-RPC
    MCP-->>Agent: 200 OK + Mcp-Session-Id header

    Agent->>ASGI: POST /mcp (Mcp-Session-Id, tools/list)
    ASGI->>Auth: Rate limit + Bearer + Host + Session check
    Auth->>MCP: Dispatch tools/list
    MCP-->>Agent: 5 read-only tool schemas + ToolAnnotations

    Agent->>ASGI: POST /mcp (Mcp-Session-Id, tools/call: list_orders)
    ASGI->>Auth: Rate limit + Bearer + Host + Session check
    Auth->>MCP: Validate StrictInt / Field bounds
    MCP->>Svc: list_orders(page, per_page, status, search)
    Svc->>WC: GET orders?page=...&per_page=...
    WC->>Store: HTTPS GET /wp-json/wc/v3/orders (Basic Auth)
    Store-->>WC: 200 JSON + X-WP-Total / X-WP-TotalPages
    WC-->>Svc: Raw JSON list + pagination headers
    Svc->>Svc: Normalize OrderSummary (extra="ignore", PII dropped)
    Svc-->>MCP: PaginatedResponse[OrderSummary]
    MCP-->>Agent: CallToolResult (structuredContent + JSON text, isError=False)
```

---

## 4. Dashboard Request Flow

```mermaid
sequenceDiagram
    autonumber
    participant User as Merchant Operator Browser
    participant Next as Next.js Server Component (:3000)
    participant ASGI as FastAPI ASGI Middleware (:8000)
    participant API as Controlled /api/* Router
    participant Svc as OrderService / ProductService
    participant Store as WooCommerce REST API

    User->>Next: GET /orders?page=1 (Signed HTTP-only session cookie)
    Next->>Next: Verify HMAC signature & expiry (redirect /login if invalid)
    Next->>Next: Validate & sanitize page param (fallback >= 1)
    Next->>ASGI: GET http://backend:8000/api/orders?page=1&per_page=10 (X-Internal-API-Key)
    ASGI->>API: Check rate limit & verify X-Internal-API-Key
    API->>API: Validate Query(ge=1, le=50)
    API->>Svc: list_orders(page=1, per_page=10)
    Svc->>Store: HTTPS GET /wp-json/wc/v3/orders
    Store-->>Svc: 200 JSON + headers
    Svc-->>API: PaginatedResponse[OrderSummary] (PII stripped)
    API-->>Next: 200 JSON
    Next-->>User: Rendered HTML table (no secrets, no raw payloads)
```

---

## 5. Error Propagation & Secret/PII Handling

### 5.1 Error Propagation Path
```text
Upstream HTTP / Network Fault (e.g., 401, 404, 429, 502, Timeout, Corrupt JSON)
  |
  v
WooCommerceClient maps to typed WooCommerceError (with zero URLs/keys in message)
  |
  v
Service Layer validates response shape -> raises InvalidResponseError if malformed
  |
  +---> FastAPI /api/* path: Global @app.exception_handler returns sanitized HTTP status + {"code", "message", "request_id"}
  |
  '---> MCP /mcp path: Tool catches WooCommerceError -> raises ToolError(safe_error_message(e)) -> CallToolResult(isError=True)
```

### 5.2 Customer PII & Secret Isolation Rules
- **Secrets (`WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, `MERCHANTOP_*_KEY`):**
  - Stored only in backend process memory from server environment/`.env` (or Next.js server process for `MERCHANTOP_INTERNAL_API_KEY`).
  - Never logged in `logger.info` / `logger.error`, never echoed in HTTP error JSON, never included in MCP tool outputs.
- **Customer PII:**
  - WooCommerce `orders` responses contain `billing` (`first_name`, `last_name`, `email`, `phone`, `address_1..2`, `city`, `postcode`), `shipping`, `customer_ip_address`, `customer_user_agent`, and `payment_details` / `meta_data`.
  - `OrderSummary` retains only `id`, `status`, `currency`, `total`, `date_created`, `line_items_count`.
  - `Order` retains only `id`, `status`, `currency`, `total`, `date_created`, `date_modified`, `payment_method`, `payment_method_title`, `customer_id`, `line_items` (where `OrderLineItem` retains only `product_id`, `name`, `quantity`, `total`).
  - `ConfigDict(extra="ignore")` guarantees all unmodeled WooCommerce fields are discarded at the Service Layer boundary before entering either `/api/*` or `/mcp` responses.
