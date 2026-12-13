# Testing and Verification Strategy — MerchantOp

MerchantOp uses a multi-layered offline test suite plus a separate opt-in live staging gate (`docs/testing/strategy.md`, `ADR-010`).

## Test Layers (Implemented Through Phase 2B)

1. **Unit Tests:**
   - Configuration, CWD-independent `.env` resolution, OS env vs. `*_FILE` precedence, missing/unreadable secret files, and `/ready` (`test_config_and_ready.py`).
   - `WooCommerceClient` URL validation (`urlparse`), `GET`-only & traversal guards, `follow_redirects=False` (`3xx` -> `ConfigurationError`), bounded transient `GET` retries + `Retry-After` cap, `X-WP-Total`/`X-WP-TotalPages` header parsing, and cancellation propagation (`test_woocommerce_client.py`, `test_woocommerce_safety.py`).
   - Domain models (`Order.line_items_count` `@computed_field`, `line_items=None` coercion, PII stripping) and services (`OrderService` payload validation, `ProductService` bounded 5-page / 250-item low-stock scan & `truncated` logic) (`test_order_models.py`, `test_product_models.py`, `test_order_service.py`, `test_product_service.py`).
   - Pure-ASGI security (`CorrelationLoggingMiddleware`, `RateLimitMiddleware` with stale-bucket eviction & `MERCHANTOP_TRUSTED_PROXIES`, `AuthMiddleware`, concurrent `asyncio.gather` rate limiting) (`test_security.py`).
2. **Lifecycle & Integration Tests:**
   - FastAPI `lifespan` shared `httpx.AsyncClient` pooling, reuse, error/cancellation cleanup (`test_http_lifecycle.py`).
   - Controlled `/api/*` endpoints, all `BE-02` error mappings (`401`, `403`, `404`, `422`, `429`, `502`, `503`, `504`, sanitized `500`), and `InvalidResponseError` guards (`test_frontend_api.py`, `test_error_handling_and_validation.py`).
3. **MCP Streamable HTTP Tests:**
   - Authenticated Streamable HTTP `ClientSession` tool discovery (5 tools), tool execution, input validation (`threshold` `0..100`), primary/secondary key rotation & revocation (`test_mcp_server.py`, `test_mcp_tools.py`, `test_mcp_validation.py`, `test_mcp_integration.py`).
4. **Live WooCommerce Staging Suite (Opt-In, Separate From CI):**
   - `@pytest.mark.live` in `backend/tests/test_live_woocommerce.py`, excluded from default `pytest` runs via `addopts = "-m 'not live'"` in `backend/pyproject.toml`. Requires `WOOCOMMERCE_LIVE_TEST=1` and real staging credentials.
5. **Frontend Static Verification:**
   - `npm run lint`, `npx tsc --noEmit`, `npm run build` in `frontend/`. (Frontend runtime/unit tests are planned for Phase 4.)

## Mocking Strategy

Default offline tests make **zero real external API calls**, using `respx` to mock WooCommerce responses and headers deterministically.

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
```bash
cd backend
# Requires WOOCOMMERCE_LIVE_TEST=1 and authorized staging store credentials
pytest -v -m live
```

### Frontend
```bash
cd frontend
npm run lint
npx tsc --noEmit
npm run build
```

## Known Limitations
- **Live WooCommerce integration: NOT VERIFIED** (no authorized WooCommerce staging store has been contacted; default CI relies solely on `respx` mocks).
- Frontend unit/E2E tests and Phase 3 MCP `/mcp` direct-mount cleanup remain scheduled for Phases 3–4.
