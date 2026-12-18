# Testing and Verification Strategy — MerchantOp

MerchantOp uses a multi-layered offline test suite plus a separate opt-in live staging gate (`docs/testing/strategy.md`, `ADR-010`).

## Test Layers (Implemented Through Phase 5A)

1. **Unit Tests:**
   - Configuration, CWD-independent `.env` resolution, OS env vs. `*_FILE` precedence, missing/unreadable secret files, `/ready`, and Phase 5A offline/live environment isolation (`test_config_and_ready.py`).
   - `WooCommerceClient` URL validation (`urlparse`), `GET`-only & traversal guards, `follow_redirects=False` (`3xx` -> `ConfigurationError`), bounded transient `GET` retries + `Retry-After` cap, `X-WP-Total`/`X-WP-TotalPages` header parsing, and cancellation propagation (`test_woocommerce_client.py`, `test_woocommerce_safety.py`).
   - Domain models (`Order.line_items_count` `@computed_field`, `line_items=None` coercion, PII stripping, `int | float | None` stock support) and services (`OrderService` payload validation, `ProductService` bounded 5-page / 250-item low-stock scan & `truncated` logic) (`test_order_models.py`, `test_product_models.py`, `test_order_service.py`, `test_product_service.py`).
   - Pure-ASGI security (`CorrelationLoggingMiddleware`, `RateLimitMiddleware` with stale-bucket eviction & `MERCHANTOP_TRUSTED_PROXIES`, `AuthMiddleware`, concurrent `asyncio.gather` rate limiting) (`test_security.py`).
2. **Lifecycle & Integration Tests:**
   - FastAPI `lifespan` shared `httpx.AsyncClient` pooling, reuse, error/cancellation cleanup (`test_http_lifecycle.py`).
   - Controlled `/api/*` endpoints, all `BE-02` error mappings (`401`, `403`, `404`, `422`, `429`, `502`, `503`, `504`, sanitized `500`), and `InvalidResponseError` guards (`test_frontend_api.py`, `test_error_handling_and_validation.py`).
3. **MCP Streamable HTTP Tests:**
   - Direct `/mcp` authenticated Streamable HTTP `ClientSession` tool discovery (5 tools), `ToolAnnotations`, `outputSchema`/`structuredContent`, `ToolError` (`isError=True`), `TransportSecuritySettings` Host/Origin protection, and primary/secondary key rotation (`test_mcp_server.py`, `test_mcp_tools.py`, `test_mcp_validation.py`, `test_mcp_integration.py`).
4. **Live WooCommerce Staging Suite (Opt-In, Separate From CI):**
   - `@pytest.mark.live` in `backend/tests/test_live_woocommerce.py`, excluded from default `pytest` runs via `addopts = "-m 'not live'"` in `backend/pyproject.toml`. Requires `WOOCOMMERCE_LIVE_TEST=1` and real staging credentials (validated fail-closed by `resolve_live_settings()`).
5. **Frontend Unit, Component & Static Verification (`frontend/`):**
   - Vitest + React Testing Library (`npm test`: session signing/rotation/expiry, password scrypt, CSRF/trusted-proxy CIDRs, login rate limiter, `api.ts` diagnostics/validation, UI component tests), plus `npm run lint`, `npx tsc --noEmit`, and `npm run build`.

## Mocking Strategy

Default offline tests make **zero real external API calls**, using `respx` in Python and mocked `fetch` responses in Vitest deterministically.

## Running the Tests

### Backend (Offline CI Suite + Static Checks)
```bash
cd backend
pytest -v
ruff check .
black --check .
mypy .
```

### Live WooCommerce Gate (Manual Staging Only)
```powershell
cd backend
$env:WOOCOMMERCE_LIVE_TEST="1"
pytest -v -m live
```

### Frontend
```bash
cd frontend
npm run lint
npx tsc --noEmit
npm test
npm run build
```

## Known Limitations
- **Live WooCommerce integration: NOT VERIFIED** (no authorized WooCommerce staging store has been contacted; default runs rely solely on mocks). See [docs/testing/woocommerce-staging-setup.md](testing/woocommerce-staging-setup.md) for staging prerequisites and empty-store caveats.
- Latest Phase 5A baseline verification recorded `176 passed, 1 deselected` backend tests (`1/177` live collected, `0` executed) and `20` frontend tests; these historical figures document that run rather than permanent guarantees.
