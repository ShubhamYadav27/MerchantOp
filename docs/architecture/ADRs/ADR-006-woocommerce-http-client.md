# ADR-006: WooCommerce HTTP Client — Lifecycle, Security, and Resilience

## 1. Status
Accepted (Implemented in Phase 2B: `backend/app/clients/woocommerce.py`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/api/router.py`, `backend/app/mcp/tools.py`)

## 2. Context
Phase 0 audit identified critical gaps in [backend/app/clients/woocommerce.py](file:///c:/MerchantOp/backend/app/clients/woocommerce.py) and [backend/app/api/router.py](file:///c:/MerchantOp/backend/app/api/router.py#L15-L16):
1. `get_wc_client()` instantiates a fresh `WooCommerceClient()` per REST request, `_get_client()` lazily opens an `httpx.AsyncClient`, and `/api/*` endpoints never call `await client.close()` -> socket/connection leaks and zero connection pooling.
2. `is_localhost` uses `startswith("http://localhost")` / `startswith("http://127.0.0.1")`, which is bypassable by hostnames such as `http://localhost.attacker.com`.
3. `woocommerce_max_retries: int = 3` in `Settings` is completely unused; transient 429/5xx/network glitches fail immediately without backoff or `Retry-After` handling.
4. `follow_redirects=False` turns `3xx` redirects into generic `UpstreamServerError`, rather than an actionable `ConfigurationError` telling the operator to configure the canonical URL.
5. Pagination headers (`X-WP-Total`, `X-WP-TotalPages`) from WooCommerce responses are discarded.

## 3. Problem
How should `WooCommerceClient` manage HTTPX connection pooling, URL/SSRF security, redirects, retries, pagination headers, and malformed responses safely and deterministically?

## 4. Options Considered

### Option A: Per-Request `httpx.AsyncClient` with `try/finally` Close
- Fixes FD leaks, **Rejected** for production performance because every request repeats TCP + TLS handshakes.

### Option B: Lifespan-Managed Shared `httpx.AsyncClient` + Explicit Test Injection
- Open one shared `httpx.AsyncClient` during FastAPI `lifespan` startup with explicit timeouts and connection pool limits, share it across `WooCommerceClient` instances, and close it cleanly on shutdown; keep `client: httpx.AsyncClient | None = None` constructor injection for isolated tests.

## 5. Decision
Adopt **Option B** with the following strict invariants:

1. **Shared HTTPX Lifecycle & Connection Limits:**
   - FastAPI `lifespan` initializes a single `httpx.AsyncClient` with:
     - `timeout=httpx.Timeout(connect=5.0, read=settings.woocommerce_timeout_seconds, write=5.0, pool=5.0)`
     - `limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=30.0)`
     - `follow_redirects=False`
   - `WooCommerceClient` accepts an injected `httpx.AsyncClient` (from `app.state.wc_http_client` in production or `respx`/test fixtures in tests) and closes owned clients only when it created a fallback client itself (`_owns_client=True`).
2. **HTTPS Enforcement, `urlparse` Validation & SSRF Prevention:**
   - Parse `normalized_store_url` with `urllib.parse.urlparse`.
   - Require `parsed.scheme == "https"` and non-empty `parsed.hostname`, **except** `parsed.scheme == "http"` when `parsed.hostname in {"localhost", "127.0.0.1", "::1"}` (exact hostname check; rejects `localhost.evil.com`, `127.0.0.1.nip.io`, userinfo `@` credentials in URL, or non-HTTP schemes).
   - Maintain strict `GET`-only invariant (`method.upper() != "GET"` raises `ValueError`).
   - Reject relative paths starting with `http://`, `https://`, `//`, or containing `..` path traversal; allow only allowlisted paths (`orders`, `orders/{id}`, `products`, `products/{id}`).
3. **Authentication Handling:**
   - Compute `Authorization: Basic <base64(key:secret)>` exclusively in memory; never pass keys in URL query parameters (`?consumer_key=...`) and never include header values in logs or exception messages.
4. **Redirect Policy (Phase 1B Decision E):**
   - Keep **`follow_redirects=False`** on all requests.
   - Any `3xx` (`300 <= status < 400`) response raises `ConfigurationError("WooCommerce store URL returned an HTTP redirect. Configure the canonical store URL directly.")` (mapped to HTTP `503` / MCP `ToolError`), never forwarding Basic Auth credentials across redirects.
5. **Bounded Transient Retry Policy (Idempotent `GET` Only):**
   - Total attempts = `1 + settings.woocommerce_max_retries` (clamped safely `0 <= max_retries <= 5`, default `3`).
   - **Retryable ONLY:** `httpx.TimeoutException`, `httpx.ConnectError` / `httpx.NetworkError`, HTTP `429`, and transient `502`/`503`/`504` (and `500`? Note: retry `500, 502, 503, 504` only because requests are strictly read-only `GET`).
   - **NEVER Retry:** `3xx` redirects (`ConfigurationError`), `400`/`404` (`NotFoundError`), `401` (`AuthenticationError`), `403` (`AuthorizationError`), or `InvalidResponseError`.
   - **Backoff & `Retry-After`:** Exponential backoff `base * (2 ** attempt) + uniform(0, jitter)` capped (e.g. `0.5s * 2^attempt`, max `8s`). On `429`, if `Retry-After` header is a valid integer/float `<= 10s`, sleep `Retry-After`; if `Retry-After > 10s` (exceeding interactive budget), raise `RateLimitError` immediately instead of blocking workers.
6. **Pagination Headers & Malformed Responses:**
   - Parse `X-WP-Total` and `X-WP-TotalPages` case-insensitively as `int | None` (ignoring non-numeric values safely) and return structured response + metadata to services.
   - Catch `ValueError` on `response.json()` and wrong root JSON types (e.g. expecting `list` on collections or `dict` on single-item lookups), raising `InvalidResponseError` (`502`).
7. **Safe Logging:**
   - Log only correlation ID, HTTP method, allowlisted path template (never query secrets), status code, retry attempt count, and latency—never `Authorization`, consumer keys, or raw response bodies.

## 6. Rationale
- Reusing one `httpx.AsyncClient` eliminates socket leaks and TLS overhead while preserving clean DI/testability via `app.state`.
- Exact `urlparse().hostname` verification + `follow_redirects=False` closes both the `localhost.evil.com` bypass and credential-forwarding redirect vectors.
- Capping `Retry-After` sleep prevents a single upstream 429 (`Retry-After: 3600`) from hanging FastAPI workers.

## 7. Trade-offs
- Merchants using HTTP->HTTPS or apex->`www.` redirects in WooCommerce must configure the final canonical `WOOCOMMERCE_STORE_URL` directly; otherwise MerchantOp fails fast with `503 CONFIGURATION_ERROR`.
- Up to `max_retries` adds bounded latency during transient upstream instability.

## 8. Security Implications
- Prevents plaintext credential exfiltration via prefix-bypassed URLs or HTTP redirects.
- Prevents retry storms on `401`/`403` (avoiding WooCommerce/WAF IP lockouts on bad credentials).

## 9. Consequences
- `backend/app/main.py` manages `app.state.wc_http_client` in `lifespan`.
- `backend/app/api/router.py` and `backend/app/mcp/tools.py` resolve the shared client cleanly.
- `WooCommerceClient` methods return both parsed JSON data and optional `PaginationMeta` (`total_items`, `total_pages`).

## 10. Acceptance Criteria
1. `http://localhost.evil.com`, `http://127.0.0.1.nip.io`, and `https://user:pass@store.com` raise `ConfigurationError`.
2. `301`/`302`/`307`/`308` responses do not follow redirects and raise `ConfigurationError` (`503`).
3. `401` and `403` execute exactly 1 upstream attempt (zero retries) and map to `AuthenticationError` / `AuthorizationError` (`502`).
4. `429` (with short `Retry-After`), `503`, and `TimeoutException` retry up to `woocommerce_max_retries` times with backoff and succeed if a subsequent attempt returns `200`.
5. `X-WP-Total` and `X-WP-TotalPages` populate `PaginatedResponse.total_items` and `total_pages`.
6. Shared `httpx.AsyncClient` is closed cleanly on FastAPI shutdown (`aclose` verified).
