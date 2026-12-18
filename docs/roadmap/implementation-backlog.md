# Implementation Backlog — MerchantOp

**Document Status:** Phases 1–4 and Phase 5A Complete (`273d50a`; `WC-03` Live WooCommerce Integration NOT VERIFIED; Phases 5B, 6, and 7 Pending)

**Source Baseline:** Phase 0 Audit Findings (`F-01`..`F-13`) + Phase 1 ADRs (`ADR-001`..`ADR-010`)  
**Rule:** Implement sequentially by phase; do not skip dependencies or weaken acceptance criteria.

---

## Implementation Progress Summary

| Phase | Tasks | Status |
| :--- | :--- | :---: |
| **Phase 2A** | `BE-03`, `SEC-02`, `SEC-03`, `SEC-04` | **COMPLETE** |
| **Phase 2B** | `BE-04`, `WC-01`, `BE-01`, `WC-02`, `WC-04`, `BE-02` | **COMPLETE** |
| **Phase 3** | `SEC-01`, `MCP-01`, `MCP-02` | **COMPLETE** |
| **Phase 4** | `FE-01`, `FE-02`, `FE-03`, `ONB-01`, `FE-04` (+ Phase 4A/4B closure) | **COMPLETE** (`4ab678e`) |
| **Phase 5A** | Offline live-test isolation (`conftest.py` / `resolve_live_settings`) & staging guide | **COMPLETE** (`273d50a`) |
| **Phase 5B** | `WC-03` authorized disposable staging verification & `T-01`..`T-12` gate | **PENDING / NOT VERIFIED** |
| **Phase 6** | `DIST-01` | **PENDING** |
| **Phase 7** | `OPS-01`, `OPS-02`, `BE-05` (final), `OPS-03` | **PENDING** |

---

## Backlog Traceability to Phase 0 Findings

| Phase 0 Finding | Mapped Backlog Task(s) |
| :--- | :--- |
| **F-01** (`/mcp/mcp` double mount) | `SEC-01` |
| **F-02** (Missing auth on `/mcp` & `/api/*`, `Host` lockout) | `SEC-02`, `SEC-03` |
| **F-03** (Missing Dockerfiles & compose gaps) | `OPS-01`, `OPS-02`, `OPS-03` |
| **F-04** (HTTPX client leak / no pooling) | `BE-01` |
| **F-05** (Incomplete exception & `ValidationError` handling) | `BE-02` |
| **F-06** (`localhost` prefix SSRF bypass) | `WC-01` |
| **F-07** (Unused retries, redirect policy, missing `X-WP-Total*`) | `WC-02`, `WC-03` |
| **F-08** (Single-page low-stock scan & drift) | `WC-04` |
| **F-09** (Frontend contract drift & `dangerouslySetInnerHTML`) | `FE-02`, `FE-03` |
| **F-10** (MCP `isError=False` & param/docs drift) | `MCP-01`, `MCP-02` |
| **F-11** (Frontend `.env`, mobile nav, `NaN`, `encodeURIComponent`, diagnostics) | `FE-01`, `FE-04`, `ONB-01` |
| **F-12** (Rate-limit scope, `_history` leak, `BaseHTTPMiddleware`) | `BE-03`, `SEC-04` |
| **F-13** (CWD-relative `.env`, `@property` JSON omission, repo hygiene) | `BE-04`, `BE-05` |

---

## Security Sequencing & Dependency-Ordered Execution Strategy (Phase 1B Final Review)

### Why `SEC-01`, `SEC-02`, and `SEC-03` Were Moved Earlier
In the initial draft backlog, `SEC-02` (`/mcp` auth) and `SEC-03` (`/api/*` auth) were deferred to Phase 5 and `SEC-01` (`/mcp` routing) to Phase 3. That created a dangerous intermediate window where Phase 2–4 deployments and local demos exposed unauthenticated sensitive merchant endpoints on port `8000`.

**Revised Sequencing Rule (Fail-Closed From Phase 2 Onward):**
1. **Phase 2A (Immediate Security & ASGI Gate — first code landed):** `BE-03` (pure-ASGI middleware) -> `SEC-02` (`/mcp` Bearer auth), `SEC-03` (`/api/*` `X-Internal-API-Key` auth, coordinated with Next.js `src/lib/api.ts`), and `SEC-04` (rate limiting on `/mcp` + `/api/*` with `MERCHANTOP_TRUSTED_PROXIES`).
2. **Phase 2B (Backend & WooCommerce Hardening):** `BE-04`, `WC-01`, `BE-01`, `WC-02`, `WC-04`, `BE-02`, `WC-03` (staging gate).
3. **Phase 3 (MCP Routing & Contract Alignment):** `SEC-01` (`/mcp` direct mount + `TransportSecuritySettings` without `_validate_host` monkeypatching) -> `MCP-01` -> `MCP-02`. *(Because `SEC-02` is already active from Phase 2A, `/mcp` is never unauthenticated before or after moving from `/mcp/mcp` to `/mcp`.)*
4. **Phase 4 (Frontend Auth, Security Fixes, & Onboarding):** `FE-01` (dashboard session auth + CSRF) -> `FE-02` -> `FE-03` -> `ONB-01` -> `FE-04`.
5. **Phase 5 (Security Hardening Audit & Adversarial Regression Gate):** Dedicated end-to-end security verification across `T-01`..`T-12` (auth bypass, CORS/CSRF, rotation, rate-limit flood, SSRF, secret/PII/mutation audits).
6. **Phase 6 (Distribution):** `DIST-01` (Agensi skill investigation & package).
7. **Phase 7 (Deployment, CI/CD, & Hygiene):** `OPS-01` -> `OPS-02` -> `BE-05` -> `OPS-03`.

**Safe Local Development Behavior (Zero Weakened Production Defaults):**
- Both production and local environments remain **strictly fail-closed** by default: unset `MERCHANTOP_MCP_API_KEY` or `MERCHANTOP_INTERNAL_API_KEY` rejects `/mcp` and `/api/*` (`401`) and causes `/ready` to return `503`.
- Local development uses explicitly generated keys in gitignored `.env` files (`openssl rand -hex 32`) and deterministic test keys in `backend/tests/conftest.py` (never secret bypass flags in production code).

---

## 1. Critical Security and Integration Blockers

### `SEC-01` — Fix `/mcp` Direct Mounting & Configurable `TransportSecuritySettings`
- **Priority:** P0 | **Phase 0 Ref:** F-01, F-02 | **Target Phase:** Phase 3 (Complete)
- **Description:** Serve Streamable HTTP directly at `/mcp` (eliminating `/mcp/mcp` -> `404`) and configure `TransportSecuritySettings` via `Settings` instead of monkeypatching `_validate_host` in tests.
- **Affected Modules:** `backend/app/main.py`, `backend/app/config.py`, `backend/tests/test_mcp_server.py`, `backend/tests/test_mcp_integration.py`
- **Required Changes:** Add `merchantop_mcp_allowed_hosts` and `merchantop_mcp_allowed_origins` to `Settings` (strict validation, local defaults, wildcards rejected); pass `TransportSecuritySettings(enable_dns_rebinding_protection=True, ...)` and `streamable_http_path="/mcp"` to `mcp_server.streamable_http_app(...)`; register `Route("/mcp", endpoint=mcp_asgi_app, include_in_schema=False)` on FastAPI after `/health`, `/ready`, and `/api/*`.
- **Dependencies:** `BE-03` (pure ASGI middleware), `SEC-02`.
- **Security Implications:** Enables real DNS-rebinding protection in production and tests (`T-04`).
- **Required Tests:** Streamable HTTP `ClientSession` test hitting `http://127.0.0.1:8000/mcp` without `_validate_host` monkeypatch; tests confirming invalid `Host` returns `421`, invalid `Origin` returns `403`, `/mcp/mcp` returns `404`, and `/sse` returns `404`.
- **Acceptance Criteria:** `POST /mcp` completes `initialize`, `tools/list`, `tools/call` with `200 OK` (no `307`).
- **Definition of Done:** Tests + `mypy` + `ruff` + `black` pass; zero monkeypatching of `TransportSecurityMiddleware`.

### `SEC-02` — Implement Bearer Authentication on `/mcp`
- **Priority:** P0 | **Phase 0 Ref:** F-02 | **Target Phase:** Phase 2A (Immediate Gate)
- **Description:** Enforce `Authorization: Bearer` token verification on all `/mcp` requests (`POST`, `GET`, `DELETE`) before session handling (`ADR-002`). Fail-closed in both local dev and production.
- **Affected Modules:** `backend/app/config.py`, `backend/app/security/`, `backend/app/main.py`, `backend/tests/conftest.py`, `backend/tests/test_mcp_integration.py`, `backend/tests/test_security.py`
- **Required Changes:** Add `merchantop_mcp_api_keys` setting; implement pure-ASGI auth guard using `hmac.compare_digest`; return `401` (`code: UNAUTHORIZED`) with `WWW-Authenticate: Bearer` on missing/invalid/unconfigured tokens; supply deterministic test keys in `conftest.py`.
- **Dependencies:** `BE-03`.
- **Security Implications:** Prevents anonymous store enumeration (`T-01`, `T-12`) and unauthenticated MCP session table exhaustion from Phase 2 onward.
- **Required Tests:** Missing token -> `401`; wrong token -> `401`; unset server token -> `401` (fail-closed); `Mcp-Session-Id` without Bearer -> `401`; dual-key rotation test; valid token -> `200`.
- **Acceptance Criteria:** Fail-closed when unconfigured or unauthorized; constant-time comparison used; no silent dev bypass.
- **Definition of Done:** All auth tests pass with zero token values logged.

### `SEC-03` — Implement Internal API-Key Authentication on `/api/*`
- **Priority:** P0 | **Phase 0 Ref:** F-02 | **Target Phase:** Phase 2A (Immediate Gate; frontend helper updated alongside)
- **Description:** Protect all controlled FastAPI `/api/*` routes with `X-Internal-API-Key` shared strictly between Next.js server and FastAPI (`ADR-002`).
- **Affected Modules:** `backend/app/config.py`, `backend/app/api/router.py`, `backend/app/security/`, `frontend/src/lib/api.ts`, `frontend/.env.example`, `.env.example`, `backend/tests/conftest.py`, `backend/tests/test_frontend_api.py`
- **Required Changes:** Add `merchantop_internal_api_key` FastAPI dependency on `router` using `hmac.compare_digest`; update Next.js server-side `fetchFromBackend` to send `X-Internal-API-Key` from server env; keep `/health` and `/ready` open.
- **Dependencies:** None (must land before exposing any Phase 2 backend API).
- **Security Implications:** Prevents direct unauthenticated access to `/api/*` if port `8000` is reachable (`T-01`).
- **Required Tests:** `/api/orders` without key -> `401`; wrong key -> `401`; unset server key -> `401` (fail-closed); valid key -> normal status; `/health` & `/ready` work without key.
- **Acceptance Criteria:** Zero `/api/*` endpoints accessible without valid `X-Internal-API-Key`.
- **Definition of Done:** Backend + frontend checks pass; zero `NEXT_PUBLIC_` exposure.

### `SEC-04` — Expand Pure-ASGI Rate Limiting to `/api/*`, Stale-Key Eviction, & Trusted Proxy Policy
- **Priority:** P1 | **Phase 0 Ref:** F-12 | **Target Phase:** Phase 2A (or Phase 5 refinement; IP policy locked in Phase 2A)
- **Description:** Apply sliding-window rate limiting to both `/mcp` and `/api/*` (exempting `/health` and `/ready`), add `Retry-After` header, evict expired IP keys, and enforce strict `MERCHANTOP_TRUSTED_PROXIES` IP/CIDR handling (`ADR-002`, `threat-model.md`).
- **Affected Modules:** `backend/app/config.py`, `backend/app/security/rate_limit.py`, `backend/tests/test_security.py`
- **Required Changes:**
  - Replace `request.url.path.startswith("/mcp")` with `/mcp` or `/api`.
  - Add optional `merchantop_trusted_proxies: str = ""` parsed via `ipaddress.ip_network` (startup `ConfigurationError` on invalid CIDR).
  - Default (`""`) or untrusted socket peer (`client.host` not in trusted CIDRs): **ignore `X-Forwarded-For`** and key strictly on `client.host`.
  - Trusted peer (`client.host` in trusted CIDRs): parse `X-Forwarded-For` right-to-left, stripping trusted proxy hops and keying on the right-most untrusted client IP.
  - Prune empty IP buckets periodically and restore `limiter` state cleanly in tests.
- **Dependencies:** `BE-03`.
- **Security Implications:** Closes DoS / upstream quota exhaustion on `/api/*`, unbounded `_history` growth, and `X-Forwarded-For` header spoofing (`T-07`, `T-12`).
- **Required Tests:**
  - `429` + `Retry-After` on both `/mcp` and `/api/*`; `/health` & `/ready` exempt.
  - Spoofed `X-Forwarded-For` ignored when `MERCHANTOP_TRUSTED_PROXIES=""` (same peer remains throttled).
  - Spoofed `X-Forwarded-For` ignored when immediate peer is outside `MERCHANTOP_TRUSTED_PROXIES`.
  - Multi-hop `X-Forwarded-For: 9.9.9.9, 198.51.100.2, 10.0.0.5` from trusted proxy `10.0.0.5` (`10.0.0.0/8`) keys on `198.51.100.2` (right-most untrusted), not spoofed `9.9.9.9`.
  - Window expiration, stale-key eviction, and global fixture restoration.
- **Acceptance Criteria:** Rate limiter enforces caps evenly across `/mcp` and `/api/*` and never trusts arbitrary `X-Forwarded-For`.
- **Definition of Done:** `test_security.py` passes cleanly without polluting subsequent tests.

---

## 2. Backend Reliability

### `BE-01` — Shared Lifespan-Managed HTTPX Connection Pool
- **Priority:** P0 | **Phase 0 Ref:** F-04 | **Target Phase:** Phase 2
- **Description:** Eliminate per-request `httpx.AsyncClient` leaks on `/api/*` by managing one shared pooled client in FastAPI `lifespan` (`ADR-006`).
- **Affected Modules:** `backend/app/main.py`, `backend/app/api/router.py`, `backend/app/mcp/tools.py`, `backend/app/clients/woocommerce.py`
- **Required Changes:** Create `app.state.wc_http_client` with explicit `Timeout` & `Limits` in `lifespan`, inject via `Request` / dependency, and `await aclose()` on shutdown; keep optional client injection for tests.
- **Dependencies:** None.
- **Security Implications:** Prevents file-descriptor exhaustion DoS (`follow_redirects=False` enforced on shared client).
- **Required Tests:** Lifespan startup/shutdown test verifying `aclose()` called; `/api/*` reuse verified with `respx`.
- **Acceptance Criteria:** Zero unclosed `httpx.AsyncClient` instances across `/api/*` and `/mcp`.
- **Definition of Done:** Tests + `mypy --strict` pass.

### `BE-02` — Complete Error Taxonomy Handlers & Upstream Schema Validation Guards
- **Priority:** P0 | **Phase 0 Ref:** F-05 | **Target Phase:** Phase 2
- **Description:** Map all 9 `WooCommerceError` subclasses (including `502` for upstream `401`/`403`, `503` for `ConfigurationError`/redirects, `504` for `TimeoutError`, `429` for `RateLimitError`, `502` for `ConnectionError`/`UpstreamServerError`/`InvalidResponseError`) plus `422`/`500` structured envelopes (`docs/api/error-taxonomy.md`), and guard `OrderService` against `line_items: None` and Pydantic `ValidationError`.
- **Affected Modules:** `backend/app/main.py`, `backend/app/api/router.py`, `backend/app/services/orders.py`, `backend/app/services/products.py`, `backend/tests/test_frontend_api.py`, `backend/tests/test_order_service.py`
- **Required Changes:** Register handlers for every `WooCommerceError` subclass + `RequestValidationError` + fallback `Exception`; include `code`, `message`, `request_id`; add FastAPI `Query`/`Path` bounds (`ge=1, le=50`, `gt=0`, `0..100`); convert service `ValidationError` to `InvalidResponseError`.
- **Dependencies:** `BE-03` (for `request_id`).
- **Security Implications:** Eliminates unhandled 500 tracebacks (`T-10`, `T-11`) and aligns upstream vs MerchantOp auth failure status codes (Decision D).
- **Required Tests:** Tests for every status code (`404`, `422`, `429`, `502`, `503`, `504`, `500`), `line_items: None`, and non-dict upstream JSON.
- **Acceptance Criteria:** Every error path matches `docs/api/error-taxonomy.md` 1:1.
- **Definition of Done:** All error-mapping tests pass with zero secret/traceback leakage.

### `BE-03` — Pure-ASGI Middleware for Request Correlation & Safe Logging
- **Priority:** P1 | **Phase 0 Ref:** F-12 | **Target Phase:** Phase 2
- **Description:** Replace `@app.middleware("http")` (`BaseHTTPMiddleware`) with pure ASGI middleware for `X-Request-ID` correlation, safe JSON logging across `/mcp`, `/api/*`, `/ready`, and non-blocking streaming (`ADR-004`, `ADR-010`).
- **Affected Modules:** `backend/app/main.py`, `backend/app/security/rate_limit.py`, `backend/tests/test_security.py`
- **Required Changes:** Implement pure ASGI classes; propagate sanitized `X-Request-ID` header + contextvar; log `time`, `level`, `request_id`, `path`, `method`, `status`, `duration_s` without headers or query strings.
- **Dependencies:** None.
- **Security Implications:** Prevents streaming buffering and log injection / secret leakage (`T-10`).
- **Required Tests:** `caplog` + response header `X-Request-ID` tests on `/mcp` and `/api/*`; confirm zero secrets/headers logged.
- **Acceptance Criteria:** Zero `BaseHTTPMiddleware` left in `main.py`.
- **Definition of Done:** Pure-ASGI tests and `test_mcp_integration.py` pass cleanly.

### `BE-04` — Deterministic `.env` Loading, `/ready` Probe, & `Order.line_items_count` Serialization
- **Priority:** P2 | **Phase 0 Ref:** F-13 | **Target Phase:** Phase 2
- **Description:** Resolve `.env` independent of CWD (`backend/.env` + CWD `.env` + optional `*_FILE`), add `GET /ready`, and switch `Order.line_items_count` from `@property` to `@computed_field` (`ADR-003`, `ADR-005`, `ADR-009`).
- **Affected Modules:** `backend/app/config.py`, `backend/app/main.py`, `backend/app/models/orders.py`, `backend/tests/`
- **Required Changes:** Update `SettingsConfigDict` path resolution; add `/ready` checking config validity without external network calls; mark `line_items_count` with `@computed_field`.
- **Dependencies:** `WC-01` (reuse strict URL validation helper in `/ready`).
- **Security Implications:** `/ready` never exposes secrets; `*_FILE` supports Docker Secrets cleanly.
- **Required Tests:** `/ready` 200 vs 503 tests; `Order.model_dump_json()` includes `line_items_count`.
- **Acceptance Criteria:** Running `uvicorn` from repo root or `backend/` loads config identically.
- **Definition of Done:** Unit & integration tests pass.

### `BE-05` — Repository Hygiene & Legacy Documentation Incremental Synchronization
- **Priority:** P2 | **Phase 0 Ref:** F-13 | **Target Phase:** Incremental per phase (final hygiene in Phase 7)
- **Description:** Remove/reconcile stray repo artifacts (`frontend/.env` stale `8010` value, `backend/MerchantOp_backend.egg-info/`) and synchronize `README.md` + legacy `docs/*.md` incrementally as each phase lands—never deleting useful legacy documentation without explicit justification.
- **Affected Modules:** `.gitignore`, `frontend/.env`, `README.md`, `backend/README.md`, `docs/architecture.md`, `docs/mcp-tools.md`, `docs/security.md`, `docs/frontend.md`, `docs/testing.md`, `docs/agent-studio.md`
- **Incremental Synchronization Rules:**
  1. **Never advertise unimplemented behavior as live:** Every doc update must distinguish **Implemented Functionality** from **Planned Functionality** (with target phase labels).
  2. **Preserve useful legacy docs:** Do not delete `README.md` or useful `docs/*.md` files; update stale sections or add canonical pointers to `docs/architecture/system-design.md`, `docs/api/mcp-contract.md`, etc. (removing obsolete pre-product artifacts only once their useful content is consolidated).
  3. **Phase-by-Phase Sync Schedule:**
     - **Phase 2:** Sync `docs/security.md` (with `urlparse`, redirects, auth, `MERCHANTOP_TRUSTED_PROXIES`, `502` upstream errors) and `docs/testing.md` (updated backend tests & `@pytest.mark.live` marker).
     - **Phase 3:** Sync `docs/mcp-tools.md`, `docs/agent-studio.md`, `backend/README.md`, and `docs/architecture.md` (`/mcp` direct routing, Bearer auth, `search`, `0..100` `<=`, `ToolError` `isError=True`).
     - **Phase 4:** Sync `docs/frontend.md` (cookie session auth, CSRF, strict types, connection diagnostics, Vitest).
     - **Phase 5A / Pre-5B:** Reconcile `README.md` and `docs/*` as an independent open-source/product repository; keep live integration marked `NOT VERIFIED` until Phase 5B passes.
     - **Phase 7:** Final sync of `README.md` and `docs/deployment/self-hosted.md` (remove `[Target Phase 7]` caveats once Dockerfiles ship).
- **Dependencies:** Each respective implementation phase.
- **Security Implications:** Prevents operators from copying stale unauthenticated or `/mcp/mcp` setup snippets.
- **Required Tests:** `git status`, secret scan, and Phase-end doc consistency check.
- **Acceptance Criteria:** Zero contradictions between implemented code and `README.md` / legacy `docs/*.md` at every phase exit gate.
- **Definition of Done:** Updated docs reviewed at each phase gate; stale artifacts cleaned.

---

## 3. WooCommerce Correctness

### `WC-01` — Strict `urlparse` HTTPS/Localhost Guard & Redirect Rejection (`3xx` -> `ConfigurationError`)
- **Priority:** P0 | **Phase 0 Ref:** F-06, F-07 | **Target Phase:** Phase 2
- **Description:** Replace `startswith("http://localhost")` with `urllib.parse.urlparse` exact hostname validation (`ADR-006`) and map `3xx` responses (`follow_redirects=False`) to actionable `ConfigurationError` (Decision E).
- **Affected Modules:** `backend/app/clients/woocommerce.py`, `backend/tests/test_woocommerce_safety.py`, `backend/tests/test_woocommerce_client.py`
- **Required Changes:** Validate `scheme`, exact `hostname in {"localhost", "127.0.0.1", "::1"}`, reject userinfo `@` in URL, reject `..` in paths, enforce `per_page >= 1`, and map `300 <= status < 400` to `ConfigurationError`.
- **Dependencies:** None.
- **Security Implications:** Closes plaintext credential SSRF bypass (`T-03`).
- **Required Tests:** `http://localhost.evil.com`, `http://127.0.0.1.nip.io`, `https://u:p@example.com`, `../users`, and `301`/`302` redirect rejection tests.
- **Acceptance Criteria:** Redirects never follow and always return `ConfigurationError` (`503`).
- **Definition of Done:** All safety tests pass.

### `WC-02` — Bounded Transient Retries (`Retry-After` + Backoff/Jitter) & `X-WP-Total*` Headers
- **Priority:** P1 | **Phase 0 Ref:** F-07 | **Target Phase:** Phase 2
- **Description:** Implement `woocommerce_max_retries` with exponential backoff + jitter for transient `GET` failures (`TimeoutException`, `ConnectError`, `429` with `Retry-After <= 10s`, `5xx`) and parse `X-WP-Total` / `X-WP-TotalPages` into `PaginatedResponse` (`ADR-006`).
- **Affected Modules:** `backend/app/clients/woocommerce.py`, `backend/app/services/orders.py`, `backend/app/services/products.py`, `backend/tests/test_woocommerce_client.py`
- **Required Changes:** Add bounded retry loop (zero retries on `401`/`403`/`404`/`3xx`/`InvalidResponseError`); return `(data, PaginationMeta)` from list methods; populate `total_items`/`total_pages`.
- **Dependencies:** `WC-01`, `BE-01`.
- **Security Implications:** Prevents retry storms on bad credentials while improving resilience under transient WooCommerce instability.
- **Required Tests:** Mocked retry sequences for `429` (`Retry-After: 0.1` vs `Retry-After: 3600`), `503` -> `200`, `TimeoutException`, zero-retry on `401`, and `X-WP-Total*` parsing.
- **Acceptance Criteria:** `woocommerce_max_retries` actively governs transient `GET` retries and pagination totals populate.
- **Definition of Done:** Tests + `mypy --strict` pass.

### `WC-03` — Live WooCommerce Staging Verification Gate
- **Priority:** P2 | **Phase 0 Ref:** Live Gap | **Target Phase:** Phase 2 Exit Gate (optional disposable store)
- **Description:** Create isolated `@pytest.mark.live` contract tests run manually against an authorized disposable WordPress + WooCommerce container or staging store using synthetic data (`ADR-010`).
- **Affected Modules:** `backend/pyproject.toml` (register `live` marker), `backend/tests/test_live_woocommerce.py`
- **Required Changes:** Add opt-in tests gated by `WOOCOMMERCE_LIVE_TEST=1` testing real auth, orders, products, pagination headers, 404, and invalid-key `502`.
- **Dependencies:** `BE-01`..`WC-04`.
- **Security Implications:** Strictly synthetic test records; credentials never committed.
- **Required Tests:** Excluded from default `pytest -m "not live"`; documented honestly as `NOT VERIFIED` until run against a real store.
- **Acceptance Criteria:** Default CI stays 100% offline; live suite succeeds when staging env vars are supplied.
- **Definition of Done:** Clean separation verified.

### `WC-04` — Bounded Multi-Page Low-Stock Scanning (`<= 5` Pages / `250` Items) & `LowStockResponse`
- **Priority:** P1 | **Phase 0 Ref:** F-08 | **Target Phase:** Phase 2
- **Description:** Implement bounded 5-page low-stock scanning (`per_page=50`, max 250 items), inclusive `qty <= threshold` (`0..100`), explicit `truncated`/`scanned_items`/`scanned_pages` metadata, and fail-fast mid-scan error propagation (`ADR-007`).
- **Affected Modules:** `backend/app/models/pagination.py`, `backend/app/services/products.py`, `backend/app/api/router.py`, `backend/tests/test_product_service.py`, `backend/tests/test_frontend_api.py`
- **Required Changes:** Add `LowStockResponse`; loop `1..5` stopping on empty/short page or `X-WP-TotalPages`; accept finite `int`/`float` (and finite numeric strings) while rejecting boolean/non-finite/non-numeric `stock_quantity`; unify `threshold` bounds `0..100`.
- **Dependencies:** `WC-02`.
- **Security Implications:** Caps upstream page sweep at 5 requests per call (`T-06`, `T-07`).
- **Required Tests:** Multi-page (3-page complete, 6-page `truncated=true`), `threshold=0`, unmanaged/null/boolean exclusion, and page-2 failure propagation.
- **Acceptance Criteria:** Matches `ADR-007` 100%.
- **Definition of Done:** All service and REST tests pass.

---

## 4. MCP Compatibility

### `MCP-01` — Align MCP Tool Schemas, `ToolAnnotations`, Structured Outputs, & `ToolError` (`isError=True`)
- **Priority:** P1 | **Phase 0 Ref:** F-10 | **Target Phase:** Phase 3 (Complete)
- **Description:** Update `backend/app/mcp/tools.py` to match `docs/api/mcp-contract.md` (`ADR-005`): canonical `search: StrictStr | None` (non-empty trimmed) on `list_orders` and `search_products`, `status` (`^[a-z0-9_-]+$`), `0..100` on `low_stock_products`, `ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)`, Pydantic `BaseModel` return types (`structuredContent`/`outputSchema`), and `ToolError(safe_error_message(e))` so failures return `isError=True`.
- **Affected Modules:** `backend/app/mcp/tools.py`, `backend/app/mcp/schemas.py`, `backend/tests/test_mcp_tools.py`, `backend/tests/test_mcp_validation.py`, `backend/tests/test_mcp_integration.py`
- **Required Changes:** Refactor the 5 tool functions to return typed models and raise `ToolError`; preserve REST `/api/products` `query` parameter; update tests.
- **Dependencies:** `SEC-01`, `BE-01`, `WC-04`.
- **Security Implications:** Ensures agents see real MCP `isError=True` on failure without leaking secrets or raw payloads (`T-05`, `T-06`).
- **Required Tests:** `tools/list` verifies exact 5 names, `annotations`, `inputSchema`, `outputSchema`; `tools/call` verifies `structuredContent` and `isError=True` on 401/404/429/5xx/validation failures.
- **Acceptance Criteria:** 100% alignment with `docs/api/mcp-contract.md`.
- **Definition of Done:** All MCP unit & Streamable HTTP tests pass without `# type: ignore`.

### `MCP-02` — Remove Test Lifespan/Host Workarounds & Reconcile Legacy MCP Docs
- **Priority:** P1 | **Phase 0 Ref:** F-01, F-10 | **Target Phase:** Phase 3
- **Description:** Clean up `test_mcp_integration.py` (no `# type: ignore`, no `_validate_host` monkeypatch, no `cancel scope` suppression) and update `docs/mcp-tools.md` & `docs/agent-studio.md` with Bearer auth + `/mcp` + canonical schemas (`ADR-004`, `ADR-010`).
- **Affected Modules:** `backend/tests/test_mcp_integration.py`, `docs/mcp-tools.md`, `docs/agent-studio.md`
- **Required Changes:** Run clean `ClientSession` over `ASGITransport` with pure ASGI middleware and real `TransportSecuritySettings`.
- **Dependencies:** `SEC-01`, `SEC-02`, `MCP-01`, `BE-03`.
- **Security Implications:** Proves host-rebinding protection and Bearer auth work end-to-end (`T-04`).
- **Required Tests:** `pytest` passes cleanly with zero teardown warnings/errors and `mypy --strict` passes on all test files.
- **Acceptance Criteria:** No security middleware is monkeypatched in any test.
- **Definition of Done:** Clean CI green.

---

## 5. Frontend Correctness and Security

### `FE-01` — Built-In Signed HTTP-Only Cookie Dashboard Auth & CSRF Guards
- **Priority:** P0 | **Phase 0 Ref:** F-02 | **Target Phase:** Phase 4 (with Phase 5 hardening)
- **Description:** Implement `/login`, `/logout`, HMAC-SHA256 signed HTTP-only session cookie validation, dual-secret rotation, expiry, `Secure`/`SameSite=Lax`, and CSRF Origin checks (`ADR-002`, `ADR-008`).
- **Affected Modules:** `frontend/src/app/login/`, `frontend/src/lib/auth.ts`, `frontend/src/middleware.ts` (or Next.js 16 proxy/guard), `frontend/src/app/layout.tsx`, `frontend/.env.example`
- **Required Changes:** Add password hash verification (`crypto.scrypt` / `timingSafeEqual`), session signing/verification helpers, `Origin` check on `POST /login` & `/logout` & Server Actions, Sign Out button in header.
- **Dependencies:** `SEC-03`.
- **Security Implications:** Closes unauthenticated dashboard exposure (`T-01`, `T-08`); zero secrets in browser JS or `localStorage`.
- **Required Tests:** Unit tests for cookie signature, tampering, expiry, rotation, and CSRF Origin rejection.
- **Acceptance Criteria:** Visiting `/` unauthenticated redirects to `/login`; valid login grants access; tampered/expired cookie fails closed.
- **Definition of Done:** Auth tests + `lint` + `tsc` + `next build` pass.

### `FE-02` — Strict TypeScript Contracts & Remove `shipping_total`, `item.id`, and `dangerouslySetInnerHTML`
- **Priority:** P1 | **Phase 0 Ref:** F-09 | **Target Phase:** Phase 4
- **Description:** Enable `@typescript-eslint/no-explicit-any`, define exact TypeScript domain interfaces matching `ADR-005`, remove non-existent `order.shipping_total`, `item.id`, and `product.description` / `dangerouslySetInnerHTML` (`ADR-008`).
- **Affected Modules:** `frontend/eslint.config.mjs`, `frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/app/orders/[id]/page.tsx`, `frontend/src/app/products/[id]/page.tsx`, `frontend/src/app/page.tsx`, `frontend/src/app/orders/page.tsx`, `frontend/src/app/products/page.tsx`, `frontend/src/app/products/low-stock/page.tsx`
- **Required Changes:** Type all responses strictly; remove `dangerouslySetInnerHTML`; key line items safely; guard null dates (`"—"`).
- **Dependencies:** `BE-02`, `WC-04`.
- **Security Implications:** Eliminates XSS sink (`T-11`).
- **Required Tests:** Component render tests for `OrderDetail` and `ProductDetail`; `eslint` and `tsc --noEmit` pass with zero `any`.
- **Acceptance Criteria:** Every UI field maps to a real backend field; zero `dangerouslySetInnerHTML`.
- **Definition of Done:** `lint`, `tsc`, `build`, and component tests pass.

### `FE-03` — Sanitize Error Handling, ID Validation, Query Encoding, & `frontend/.env`
- **Priority:** P1 | **Phase 0 Ref:** F-09, F-11 | **Target Phase:** Phase 4
- **Description:** Remove raw `res.details` exposure in `src/lib/api.ts`, validate numeric IDs before calling backend, clamp `NaN` page/threshold params, `encodeURIComponent(query)` on pagination links, update `/mcp-tools` & `/products/low-stock` truncation UI, and clean stale port `8010` in `frontend/.env` (`ADR-008`).
- **Affected Modules:** `frontend/src/lib/api.ts`, `frontend/src/app/orders/page.tsx`, `frontend/src/app/products/page.tsx`, `frontend/src/app/products/low-stock/page.tsx`, `frontend/src/app/mcp-tools/page.tsx`, `frontend/.env`
- **Required Changes:** Parse structured `{code, message, request_id}` errors safely; render clean user messages + `request_id`; disable Next pagination when `page >= total_pages` or `items.length < per_page` (order search/status filtering on `/orders` remains unimplemented/future).
- **Dependencies:** `BE-02`, `WC-04`, `FE-02`.
- **Security Implications:** Eliminates path-injection into server fetch (`T-03`) and raw upstream/exception text rendering (`T-10`).
- **Required Tests:** `api.ts` unit tests for invalid IDs, `502`/`503`/`429` error parsing, and `NaN` guards.
- **Acceptance Criteria:** Zero raw `res.text()` displayed; pagination and search work with special characters.
- **Definition of Done:** Unit tests + static checks pass.

### `FE-04` — Responsive Mobile Navigation, Loading Skeletons, & UI Test Suite Setup
- **Priority:** P2 | **Phase 0 Ref:** F-11 | **Target Phase:** Phase 4
- **Description:** Fix mobile header nav overflow in `layout.tsx`, add Next.js `loading.tsx` skeletons, and establish Vitest + React Testing Library suite (`ADR-008`, `ADR-010`).
- **Affected Modules:** `frontend/src/app/layout.tsx`, `frontend/src/app/**/loading.tsx`, `frontend/package.json`, `frontend/src/__tests__/`
- **Required Changes:** Responsive nav wrap/toggle menu; loading states; Vitest setup + page/lib tests.
- **Dependencies:** `FE-01`..`FE-03`.
- **Security Implications:** None beyond preserving UI isolation.
- **Required Tests:** `npm test`, `npm run lint`, `npx tsc --noEmit`, `npm run build`.
- **Acceptance Criteria:** Zero horizontal overflow on mobile (`375px`), tablet (`768px`), and desktop (`1280px`).
- **Definition of Done:** All frontend tests and build pass.

---

## 6. Deployment and Operations

### `OPS-01` — Author Production Multi-Stage Non-Root `backend/Dockerfile` & `frontend/Dockerfile`
- **Priority:** P0 | **Phase 0 Ref:** F-03 | **Target Phase:** Phase 7
- **Description:** Create hardened multi-stage non-root Dockerfiles for backend and frontend (`ADR-009`).
- **Affected Modules:** `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/next.config.ts` (`output: "standalone"`), `.dockerignore`
- **Required Changes:** Python 3.12 slim non-root (`--workers 1`, `HEALTHCHECK /health`); Node 22 alpine standalone non-root (`HEALTHCHECK`).
- **Dependencies:** Phases 2–5 complete.
- **Security Implications:** Non-root UID `10001`, minimal runtime attack surface (`T-09`).
- **Required Tests:** Build both images, inspect non-root `USER`, verify `HEALTHCHECK` reports `healthy`.
- **Acceptance Criteria:** Both images build reproducibly from clean checkout.
- **Definition of Done:** Docker build & healthcheck pass.

### `OPS-02` — Fix `docker-compose.yml` Networking, Env Isolation, & Resource Limits
- **Priority:** P0 | **Phase 0 Ref:** F-03 | **Target Phase:** Phase 7
- **Description:** Update `docker-compose.yml` (`name: merchantop`, private network, `BACKEND_URL=http://backend:8000`, `MERCHANTOP_*` wiring, zero `WOOCOMMERCE_*` on `frontend`, resource limits, `restart: unless-stopped`) and separate dev hot-reload into `docker-compose.override.yml` (`ADR-009`).
- **Affected Modules:** `docker-compose.yml`, `docker-compose.override.yml` (dev), `.env.example`
- **Required Changes:** Wire all required env vars and optional `*_FILE` secret pattern; remove production bind mounts from `docker-compose.yml`.
- **Dependencies:** `OPS-01`.
- **Security Implications:** Keeps WooCommerce secrets isolated to `backend` and avoids exposing `backend:8000` publicly without reverse proxy (`T-09`).
- **Required Tests:** `docker compose config` and `docker compose up --build` smoke test (`/health`, `/ready`, `/mcp`, `/` UI).
- **Acceptance Criteria:** Frontend communicates with `http://backend:8000`; `frontend` container env has zero `WOOCOMMERCE_*` keys.
- **Definition of Done:** Compose stack starts healthy and passes smoke probes.

### `OPS-03` — CI/CD GitHub Actions Pipeline & Release Checklist
- **Priority:** P2 | **Phase 0 Ref:** Governance | **Target Phase:** Phase 7
- **Description:** Add `.github/workflows/ci.yml` automating backend (`pytest`, `ruff`, `black`, `mypy`), frontend (`npm test`, `lint`, `tsc`, `build`), secret/hygiene checks, and `docker compose config` (`ADR-010`).
- **Affected Modules:** `.github/workflows/ci.yml`, `docs/deployment/self-hosted.md`, `README.md`
- **Required Changes:** Configure deterministic offline CI workflow + release tagging instructions.
- **Dependencies:** `OPS-02`, `FE-04`, `MCP-02`.
- **Security Implications:** Automated regression gate preventing unreviewed secret/lint/type regressions.
- **Required Tests:** Workflow syntax validation and full local run of all CI steps.
- **Acceptance Criteria:** Every PR/push executes full backend, frontend, and compose validation offline.
- **Definition of Done:** Green CI run documented.

---

## 7. Product Onboarding

### `ONB-01` — Operator Connection Diagnostics & Readiness Dashboard View
- **Priority:** P1 | **Phase 0 Ref:** F-11 | **Target Phase:** Phase 4
- **Description:** Upgrade Dashboard (`/`) and `/security` to show distinct operational health (`/health`), store config readiness (`/ready`), live WooCommerce connectivity test status (`502` vs `503` vs `200` with remediation guidance), and masked/non-secret store host metadata (`ADR-008`, `ADR-009`).
- **Affected Modules:** `frontend/src/app/page.tsx`, `frontend/src/app/security/page.tsx`, `frontend/src/lib/api.ts`
- **Required Changes:** Fetch `/health`, `/ready`, and `/api/orders?per_page=1`; render clear diagnostic states ("Backend Offline", "Store Credentials Not Configured", "WooCommerce Auth Failed — check read-only key", "Store Redirect Detected", "Connected") without storing credentials from UI.
- **Dependencies:** `BE-04`, `FE-01`, `FE-03`.
- **Security Implications:** Never exposes raw `ck_`/`cs_` secrets or allows arbitrary URL testing from UI (`ADR-003`).
- **Required Tests:** Component/integration tests across 200, 502, 503, and offline states.
- **Acceptance Criteria:** An operator deploying for the first time can immediately diagnose why a store connection failed and how to fix `.env`.
- **Definition of Done:** Tests + UI checks pass.

---

## 8. Distribution and Agent Skill

### `DIST-01` — Investigate Agensi Skill Spec & Package Read-Only MerchantOp Skill
- **Priority:** P2 | **Phase 0 Ref:** Phase 0 Deliverable 9 | **Target Phase:** Phase 6
- **Description:** Research Agensi's official `SKILL.md` format, ZIP packaging, runtime rules, credential model, and commercial terms; create a separate Agent Skill guiding agents through daily low-stock review, order lookup, product availability checks, and operations summaries using a merchant's deployed MerchantOp MCP server (`Principle 5B`).
- **Affected Modules:** New `skill/` (or `skills/merchantop/`) package + `docs/distribution/agensi.md`
- **Required Changes:** Write `SKILL.md`, workflow prompts, and setup guide referencing MerchantOp `/mcp` + Bearer auth without embedding any runtime or credentials in the ZIP.
- **Dependencies:** `MCP-01`, `MCP-02`, `OPS-02`.
- **Security Implications:** Zero credentials or source code secrets inside skill package; clearly documents read-only boundary.
- **Required Tests:** Validate `SKILL.md` schema/packaging rules and test workflow prompts against live local MerchantOp MCP server with supported MCP client.
- **Acceptance Criteria:** Installable skill package verified cleanly with zero credentials.
- **Definition of Done:** Verified skill package + documented client limitations.

---

## 9. Future Multi-Tenant SaaS (Stage B — Deferred Gate)

### `SAAS-01` — Multi-Tenant Architecture Milestone (Explicitly Deferred Beyond Stage A)
- **Priority:** Deferred | **Phase 0 Ref:** Scope Lock | **Target Phase:** Stage B (Post-Stage A)
- **Description:** Do **not** implement until Stage A is stable and multi-tenant demand justifies a separate architectural milestone (`ADR-001`).
- **Affected Modules:** Future control plane, encrypted DB, KMS vault, billing, tenant-scoped rate limiter.
- **Required Prerequisites Before Starting:**
  1. Explicit tenant & RBAC data model.
  2. Persistent relational DB + migrations.
  3. Encrypted credential vault (envelope encryption / KMS) + key rotation.
  4. Per-tenant authorization, rate limiting, and noisy-neighbor isolation.
  5. Cross-tenant isolation test suite, audit trails, backup/recovery runbooks, and Stage B threat model.
- **Acceptance Criteria & Definition of Done:** Formal Phase 1B-equivalent design review and security sign-off prior to writing Stage B code.
