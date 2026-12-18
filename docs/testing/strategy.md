# Testing Strategy — MerchantOp

**Document Status:** Implemented Testing Strategy Through Phase 5A (`ADR-010`)

**Reconciliation Note:** Expands [docs/testing.md](../testing.md) with frontend Vitest/React Testing Library verification, security regression mapping (`T-01`..`T-12`), clean Streamable HTTP fixture lifecycle, and a separate opt-in live WooCommerce staging gate.

---

## 1. Testing Pyramid

```text
                    / \
                   /   \    Live Staging Gate (@pytest.mark.live, manual/staging only)
                  /-----\
                 /  E2E  \  Mocked Streamable HTTP MCP + Frontend BFF E2E
                /---------\
               /Integration\ FastAPI /api/*, /ready, Auth, Rate Limit, MCPServer
              /-------------\
             /  Unit Tests   \ WooCommerceClient, Models, Services, Session/Crypto, Lib/API
            /-----------------\
           /   Static Gates    \ pytest, ruff, black, mypy --strict, eslint, tsc, next build
```

---

## 2. Directory & Naming Conventions

- **Backend (`backend/tests/`):**
  - `conftest.py`: Shared deterministic mock env fixtures (auto-restored via `monkeypatch`, zero real keys, zero leaked global state).
  - Unit tests: `test_config.py`, `test_woocommerce_client.py`, `test_woocommerce_safety.py`, `test_order_models.py`, `test_product_models.py`, `test_order_service.py`, `test_product_service.py`, `test_security.py`.
  - Integration / E2E tests: `test_health.py`, `test_frontend_api.py`, `test_mcp_server.py`, `test_mcp_tools.py`, `test_mcp_validation.py`, `test_mcp_integration.py`, `test_e2e_flows.py`.
  - Live staging contract suite (excluded from default offline `pytest`): `test_live_woocommerce.py` marked `@pytest.mark.live`.
- **Frontend (`frontend/src/__tests__/` or co-located `*.test.ts(x)`):**
  - Unit & component tests (Vitest + React Testing Library planned in Phase 4/7) for auth cookie signing/expiry/rotation, CSRF origin checks, `src/lib/api.ts`, and key pages (`Orders`, `OrderDetail`, `Products`, `ProductDetail`, `LowStock`, `McpTools`, `Security`).

---

## 3. Layer-by-Layer Testing Approach

### 3.1 Unit Testing (Backend)
- **`WooCommerceClient` (`ADR-006`):**
  - Exact `urlparse` checks (`https://` required; `http://localhost`, `http://127.0.0.1`, `http://[::1]` allowed; `http://localhost.evil.com`, `http://127.0.0.1.nip.io`, `https://user:pass@host` rejected with `ConfigurationError`).
  - `GET`-only enforcement (`POST`/`PUT`/`PATCH`/`DELETE` raise `ValueError`).
  - Arbitrary URL / `..` path traversal blocked.
  - `follow_redirects=False` verified (`301`/`302`/`307` raise `ConfigurationError`, zero second request made).
  - Bounded transient retries (`429` respecting `Retry-After <= 10s`, `502`/`503`/`504`, `TimeoutException`, `ConnectError`) vs **zero retries** on `401`, `403`, `404`, `3xx`, and `InvalidResponseError`.
  - `X-WP-Total` and `X-WP-TotalPages` header parsing (valid ints, missing headers, malformed non-int headers).
  - Shared `httpx.AsyncClient` injection vs owned client cleanup (`aclose()`).
- **Models & Services (`ADR-005`, `ADR-007`):**
  - `Order`, `OrderSummary`, `OrderLineItem`, `Product`, `ProductSummary`, `LowStockResponse`: verify `extra="ignore"` drops `billing`, `shipping`, `email`, `phone`, `meta_data`, `description`; verify `Order.line_items_count` serializes in JSON (`@computed_field`).
  - `OrderService` edge cases: `line_items: None` or non-list; malformed upstream JSON -> `InvalidResponseError`.
  - `ProductService.find_low_stock_products`: inclusive `qty <= threshold`, `threshold=0`, exclusion of `manage_stock=False` / `None` / boolean / non-numeric stock, multi-page scan (`1..5` pages), early stop on `total_pages < 5` or `< 50` items, `truncated=True` at `250` items (`total_pages > 5`), and mid-scan error propagation on page 2.

### 3.2 Integration Testing (FastAPI & Auth)
- Use `httpx.ASGITransport(app=app)` + `respx` inside lifespan-aware async fixtures.
- Test `/health` (`200`, unauthenticated, never rate-limited) and `/ready` (`200` when configured, `503` when missing/invalid config, unauthenticated).
- Test `/api/*`:
  - `401 UNAUTHORIZED` when `X-Internal-API-Key` is missing/wrong.
  - `422 VALIDATION_ERROR` on invalid query bounds (`page=0`, `per_page=51`, `threshold=-1`, `threshold=101`, `order_id=0`, `query=""`).
  - Full error taxonomy mapping: upstream `401` -> `502 UPSTREAM_AUTH_FAILED`, upstream `403` -> `502 UPSTREAM_ACCESS_DENIED`, `404` -> `404`, `3xx` -> `503 CONFIGURATION_ERROR`, `429` -> `429`, `Timeout` -> `504`, `ConnectError`/`5xx`/corrupt JSON -> `502`.
  - Rate limit `429` + `Retry-After` + window recovery + stale-IP eviction, ensuring `limiter` state is cleanly restored after each test.

### 3.3 MCP Protocol Testing (`ADR-004`, `ADR-005`, `ADR-010`)
- Connect real `mcp.client.streamable_http.streamable_http_client` directly to **`http://127.0.0.1/mcp`** (or configured `testserver/mcp`) with valid `Authorization: Bearer` header.
- **Strict Test Integrity Rule:** Remove `# type: ignore`, remove `TransportSecurityMiddleware._validate_host` monkeypatching, remove `_has_started` mutation, and remove `cancel scope` exception swallowing. Test real host validation via `MERCHANTOP_ALLOWED_HOSTS`.
- Verify:
  - `initialize()` succeeds with `200 OK` (no `307` redirect).
  - `tools/list` returns **exact 5 tools**, `ToolAnnotations(readOnlyHint=True)`, `inputSchema`, `outputSchema`, and canonical parameter names (`search` on `list_orders`, `0..100` on `low_stock_products`).
  - `tools/call` succeeds for all 5 tools with `structuredContent` and `isError=False`.
  - Upstream errors (`401`, `404`, `429`, `500`, `Timeout`, `3xx`) return **`CallToolResult(isError=True)`** with sanitized text (`docs/api/error-taxonomy.md`).
  - No `/sse` or `/events` route exists (`404`).

### 3.4 Frontend Testing (`ADR-008`)
- **Static Gates:** `npm run lint` (with `@typescript-eslint/no-explicit-any` enabled), `npx tsc --noEmit`, `npm run build`.
- **Unit / Component Tests (Phase 4/7):**
  - Session cookie sign/verify, expiration rejection, dual-secret rotation verification, `HttpOnly`/`SameSite=Lax`/`Secure` cookie attributes, and CSRF Origin mismatch rejection on `/login` & `/logout`.
  - `src/lib/api.ts`: `id` regex guard rejects `../` or non-numeric IDs; `X-Internal-API-Key` sent server-side; structured error JSON parsed without forwarding raw HTML/stack traces.
  - Page components: `OrderDetail` renders without `shipping_total` or `undefined` keys; `ProductDetail` renders safe escaped text (no `dangerouslySetInnerHTML`); `LowStock` renders truncation alert when `truncated=true`; `Orders`/`Products` handle `page=abc` (`NaN` fallback) and `date_created=null`.

### 3.5 Security Regression Matrix (`threat-model.md` Coverage)
Every threat `T-01`..`T-12` requires a dedicated automated regression test:
- `T-01`, `T-12`: Missing/wrong Bearer token on `POST/GET/DELETE /mcp` (even with valid `Mcp-Session-Id`) -> `401`; missing `X-Internal-API-Key` on `/api/*` -> `401`.
- `T-02`, `T-10`: Error/log capture (`caplog`) assertions confirming zero `ck_`, `cs_`, `Basic `, `Bearer `, or `MERCHANTOP_*` values in responses or logs; repo static scan for secrets.
- `T-03`: SSRF checks (`http://localhost.evil.com`, `169.254.169.254`, `../`, `302` redirect).
- `T-04`: Invalid `Host` header to `/mcp` -> `421` (without monkeypatch).
- `T-05`: Realistic WooCommerce order JSON with `billing`, `shipping`, `email`, `phone`, `meta_data` stripped from both `/api/*` and `/mcp`.
- `T-06`: `StrictInt` float/string rejection, `per_page=51`, `threshold=101`, `len(search)=101`, non-`GET` rejection.
- `T-07`, `T-12`: Rate limiting on `/mcp` and `/api/*` + `/health` & `/ready` exemption; `X-Forwarded-For` ignored by default (socket peer IP used) and ignored when peer is outside `MERCHANTOP_TRUSTED_PROXIES`; right-most untrusted hop extracted when peer matches `MERCHANTOP_TRUSTED_PROXIES` CIDR (defeating spoofed left-most entries).
- `T-08`: Cross-origin CSRF tests on `/login`/`/logout`/Server Actions + restrictive CORS check.
- `T-11`: `line_items: null`, invalid JSON, non-dict JSON -> `502`; `<script>` in product `name` escaped cleanly in React.

### 3.6 WooCommerce Mock Tests vs. Live Staging Tests
- **Default CI (`pytest`):** 100% deterministic, offline, `respx`-mocked HTTP responses simulating realistic WooCommerce v3 payloads and headers (`X-WP-Total`, `X-WP-TotalPages`, `Retry-After`). Zero external network calls.
- **Live WooCommerce Contract Suite (`-m live`):** Never runs in default CI; requires authorized disposable WordPress + WooCommerce Docker or staging store with synthetic test products/orders (zero real customer data). Verifies live auth, headers, pagination, 404s, bad-key `502 UPSTREAM_AUTH_FAILED`, and timeout behavior. Until executed against a real store, live verification status MUST be reported as **NOT VERIFIED**.

---

## 4. CI & Coverage Expectations

- **Required CI Gates on Every Change:**
  - Backend: `pytest` (`0` failed, `0` errors, excluding `-m live`), `ruff check .`, `black --check .`, `mypy .` (`strict = true`).
  - Frontend: `npm test` (once added in Phase 4), `npm run lint`, `npx tsc --noEmit`, `npm run build`.
  - Containers (Phase 7): `docker compose config` and container build/health smoke check.
- **Coverage Expectations:** Prioritize **100% branch coverage of security boundaries** (URL/SSRF validation, auth checks, `GET`-only guard, PII stripping, all 9 error mappings, and rate limiting) and full behavior coverage of all 5 MCP tools and `/api/*` routes rather than chasing an arbitrary global percentage target. *(No coverage percentages are claimed or fabricated in Phase 1B.)*
