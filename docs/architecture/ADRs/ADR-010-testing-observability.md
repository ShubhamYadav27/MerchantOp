# ADR-010: Testing Architecture and Observability

## 1. Status
Accepted (Phases 2A, 2B, & 3 Backend Testing/Observability Implemented; Phase 4 Frontend Vitest Suite Pending)

## 2. Context
Phase 0 audit uncovered test isolation gaps and observability limitations:
1. [test_mcp_integration.py](file:///c:/MerchantOp/backend/tests/test_mcp_integration.py#L1-L66) uses `# type: ignore` file-wide, monkeypatches `TransportSecurityMiddleware._validate_host` (`L14-16`), mutates private `mcp_server.session_manager._has_started` (`L28`), swallows `cancel scope in a different task` exceptions (`L32-37, L61-66`), and targets `/mcp/mcp`.
2. [test_security.py](file:///c:/MerchantOp/backend/tests/test_security.py#L30,L46,L70) mutates global `limiter.requests` and `limiter.window_seconds` without restoring them.
3. [test_frontend_api.py](file:///c:/MerchantOp/backend/tests/test_frontend_api.py) lacks tests for `401`, `403`, `429`, `502`, `503`, `504`, invalid query bounds, and response payloads.
4. `frontend/` has **zero automated tests** (only `eslint`, `tsc`, `next build`).
5. `main.py:41` only logs `/mcp*` requests (skipping `/api/*`), lacks `X-Request-ID` correlation, and uses `BaseHTTPMiddleware` rather than pure ASGI middleware.

## 3. Problem
How should MerchantOp structure its test pyramid, eliminate test-isolation hacks (`_validate_host` monkeypatch, cancel-scope suppression), add frontend verification, separate deterministic mock tests from live staging tests, and provide safe observability?

## 4. Options Considered

### Option A: Retain Current Backend-Only Unit/Mock Tests with Monkeypatches
- **Rejected:** Masks real host-validation bugs, leaks global rate-limiter state, leaves frontend auth/UI regressions untested, and provides no request correlation in production logs.

### Option B: Clean Layered Testing Pyramid + Pure-ASGI Observability + Separate Live Gate
- Fix root causes of ASGI/lifespan/host-security test hacks, add comprehensive negative/security tests, add frontend unit/route tests, enforce correlation-ID structured logging with secret redaction, and keep live WooCommerce testing cleanly isolated from deterministic offline CI.

## 5. Decision
Adopt **Option B**:

1. **Test Pyramid & Isolation Rules:**
   - **Unit Tests (`backend/tests/unit/` or cleanly grouped files):** Pure offline tests for `Settings`, `WooCommerceClient` (`urlparse`, `GET`-only, `follow_redirects=False`, retries, `Retry-After`, header parsing), Pydantic models (`@computed_field`, PII drop), `OrderService`/`ProductService` (edge cases: `line_items: None`, `ValidationError` -> `InvalidResponseError`, bounded 5-page low-stock scan), rate limiter (eviction, window expiry, thread/async safety), and auth token verification.
   - **Integration Tests:**
     - FastAPI `/api/*`, `/health`, `/ready` via `ASGITransport` + `respx` covering all 9 error mappings (`502` on upstream 401/403, `503` on missing config/redirects, `504` on timeout, `429`, `422`, `404`), internal API key auth (`401`), and rate limits.
     - **Real Streamable HTTP MCP Tests (`POST /mcp`):** Remove `# type: ignore`, remove `TransportSecurityMiddleware._validate_host` monkeypatch (configure `MERCHANTOP_MCP_ALLOWED_HOSTS` and `MERCHANTOP_MCP_ALLOWED_ORIGINS` cleanly via `Settings`), build isolated app instances via `create_app()` and manage `lifespan_context` within each test's task scope (zero `_has_started` mutation or `cancel scope` exception swallowing), and verify Bearer auth, `Host`/`Origin` rejection (`421`/`403`), `tools/list` (5 tools + `ToolAnnotations` + `outputSchema`), `tools/call`, and `isError=True`.
   - **Frontend Tests:** Add Vitest + React Testing Library (or Node test runner + Playwright smoke where appropriate) in Phase 4/7 covering `src/lib/api.ts` (ID validation, `X-Internal-API-Key` attachment, error sanitization, `NaN` clamping), signed HTTP-only cookie session helpers, CSRF origin check, and page component rendering (including `OrderDetail`, `ProductDetail` without `dangerouslySetInnerHTML`, `LowStock` truncation banner).
   - **End-to-End Tests:** Full mocked E2E verification for both paths (MCP Client -> `/mcp` -> `respx`; Frontend BFF -> `/api/*` -> `respx`), plus static secret/PII/mutation audits.
   - **Security Regression Tests:** Every threat `T-01`..`T-12` in `docs/security/threat-model.md` maps directly to named automated tests.
   - **Live WooCommerce Contract Tests (Separate Gate):** Marked `@pytest.mark.live` (excluded from default offline `pytest`), executed only when authorized disposable/staging WooCommerce env vars are explicitly provided (`WOOCOMMERCE_LIVE_TEST=1`), using synthetic non-PII test data only.
   - **Zero Global State Leaks:** All test fixtures modifying `settings` or `limiter` MUST restore original values via `monkeypatch` or `yield` teardown.

2. **Observability & Safe Logging Architecture:**
   - **Pure ASGI Correlation & Logging Middleware (`backend/app/main.py`):**
     - Read incoming `X-Request-ID` (sanitized alphanumeric/UUID `<= 64` chars) or generate a UUIDv4 `request_id`; attach `X-Request-ID` to all HTTP responses and error envelopes (`docs/api/error-taxonomy.md`).
     - Log structured JSON events for **all** `/mcp`, `/api/*`, `/ready` (and non-200 `/health`) requests: `time`, `level`, `request_id`, `path` (route path only—**never** query strings or raw URLs), `method`, `status`, `duration_s`, `error_code` (if error).
   - **Strict Secret Redaction & PII Minimization:**
     - Never log `Authorization`, `X-Internal-API-Key`, `Cookie`, `WOOCOMMERCE_CONSUMER_*`, `MERCHANTOP_*` tokens, tool arguments containing free-text search, or raw WooCommerce payloads.
     - WooCommerce client logs retry attempts (`attempt`, `max_attempts`, `status`, `delay_s`) using sanitized path templates only (`orders`, `products/{id}`).
   - **Health & Error Monitoring:**
     - `/health` for container liveness; `/ready` for config readiness; structured JSON logs compatible with standard Docker/stdout log collectors (`docker logs`, Loki, CloudWatch).

## 6. Rationale
- Eliminating `_validate_host` monkeypatching and cancel-scope swallowing ensures integration tests actually prove production host security and clean ASGI teardown.
- Separating `@pytest.mark.live` tests from deterministic offline `respx` CI prevents flaky external dependencies while maintaining an honest, repeatable staging verification gate.
- `X-Request-ID` across UI error banners, FastAPI logs, and error JSON lets operators correlate user-visible failures to backend logs without exposing stack traces.

## 7. Trade-offs
- Adding Vitest/Playwright introduces minimal frontend devDependencies in Phase 4/7 (carefully scoped and justified by Phase 0's finding of 0 frontend tests).
- Per-test MCP lifespan creation adds slight test runtime overhead in exchange for zero task-group teardown corruption.

## 8. Security Implications
- Ensures security controls (`TransportSecurityMiddleware`, Bearer auth, `X-Internal-API-Key`, CSRF, `urlparse` SSRF guard) are tested *as configured in production*, never bypassed in test fixtures.
- Guarantees logs remain safe to ship to centralized log collectors without leaking store secrets or customer PII.

## 9. Consequences
- Phase 2–5 add pure ASGI middleware, `request_id` propagation, comprehensive backend tests, and remove `# type: ignore` + monkeypatches in `test_mcp_integration.py`.
- Phase 4/7 add frontend unit/integration tests and update `docs/testing.md` / `docs/testing/strategy.md` accordingly.

## 10. Acceptance Criteria
1. `pytest` passes with `0` errors, `0` skipped security checks, zero `_validate_host` monkeypatches, and zero cancel-scope exception suppression.
2. `mypy --strict`, `ruff check`, and `black --check` pass across all source and test files (no file-wide `# type: ignore` on `test_mcp_integration.py`).
3. Every threat `T-01`..`T-12` in `threat-model.md` has a passing automated test.
4. `X-Request-ID` appears in `/api/*` response headers, error JSON, and structured backend logs with zero secret/header strings in `caplog`.
5. Frontend test suite verifies auth cookie signing/verification, `api.ts` sanitization, and key UI components alongside `lint`, `tsc`, and `next build`.
