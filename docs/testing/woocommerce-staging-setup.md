# WooCommerce Staging Setup & Live Verification Guide — MerchantOp

> **Status Notice:** **Live WooCommerce integration is currently NOT VERIFIED.**
> No external WordPress or WooCommerce staging store has been created or contacted, and no live WooCommerce tests have executed. Based on the latest Phase 5A verification results, offline automated checks run without contacting any store (`176 passed, 1 deselected` backend pytest tests via `respx`, live collection `1/177` collected / `176 deselected` with zero executed, `ruff check .` all checks passed, `black --check .` `42` files unchanged, `mypy .` `42` source files clean, and `20` frontend tests via mocked `fetch` responses). These figures reflect the latest Phase 5A verification run rather than permanent guarantees.

---

## 1. Purpose and Scope

This guide prepares operators and engineers to connect a single-merchant **MerchantOp** instance to a disposable WordPress + WooCommerce staging store for **read-only** verification.

Scope strictly covers:
- Preparing a compatible WooCommerce REST API v3 staging environment.
- Seeding deterministic read-only test fixtures (products and orders).
- Generating **Read-only** WooCommerce consumer keys (`ck_...` / `cs_...`).
- Configuring `backend/.env` and `frontend/.env` safely without exposing secrets.
- Running the opt-in `@pytest.mark.live` suite and verifying dashboard **Connection Diagnostics**.
- Revoking credentials and tearing down the staging sandbox afterward.

MerchantOp enforces a strict read-only boundary (`GET`-only `WooCommerceClient`, five read-only MCP tools, zero merchant mutations). Do **not** grant write permissions to staging keys.

---

## 2. Prerequisites

- Local Python `>= 3.12` with `backend/.venv` installed (`pip install -e ".[dev]"`).
- Local Node.js `>= 20` (tested on `v24.11.0`) with `frontend/node_modules` installed (`npm install`).
- Access to a disposable WordPress + WooCommerce staging store (isolated sandbox or local WordPress container—never a live production merchant store with real customer PII).
- `openssl` (or Python `secrets`) for generating high-entropy 32-byte keys, plus Node.js for generating `MERCHANTOP_ADMIN_PASSWORD_HASH` via `frontend/scripts/hash-password.mjs`.

---

## 3. Compatible Staging Environment Requirements

From direct inspection of `validate_store_url` (`backend/app/config.py`) and `WooCommerceClient` (`backend/app/clients/woocommerce.py`), a staging store **must** satisfy all of the following:

| Requirement | Enforced Implementation Behavior |
|---|---|
| **Transport & Scheme** | Production/remote staging URLs must use `https://`. Plain `http://` is permitted **only** when the exact parsed hostname is `localhost`, `127.0.0.1`, or `::1` (`LOCAL_HTTP_HOSTS`). Subdomain lookalikes (`http://localhost.evil.com`, `http://127.0.0.1.nip.io`) are rejected with `ConfigurationError`. |
| **Valid TLS Certificate** | `httpx.AsyncClient` enforces TLS certificate verification (`verify=True`). Self-signed or untrusted HTTPS certificates fail with `ConnectionError` (`502 UPSTREAM_UNAVAILABLE`). |
| **Zero HTTP Redirects (`3xx`)** | `follow_redirects=False` is enforced on every request. Any `301`/`302`/`307`/`308` redirect (such as HTTP->HTTPS or `apex`->`www.`) raises `ConfigurationError` (`503`) immediately so Basic Auth credentials are never forwarded. Configure the **exact canonical origin**. |
| **Clean Base URL** | `WOOCOMMERCE_STORE_URL` must not contain whitespace, control characters, embedded `user:pass@` credentials, query strings (`?`), or fragments (`#`). Nonstandard ports (e.g., `:8443`, `:8080`) are supported. |
| **DNS & Reachability** | `validate_store_url` performs syntactic URL validation without hardcoded private-IP blocks; at runtime `httpx` resolves the hostname via the host/container DNS resolver. Public temporary staging domains (or local containers at `http://127.0.0.1:<port>`) work if TLS and redirect rules pass. |
| **WooCommerce REST API v3** | Permalinks enabled (WordPress "Post name" recommended) so `/wp-json/wc/v3/orders` and `/wp-json/wc/v3/products` resolve directly without legacy `?rest_route=` queries. `WooCommerceClient` appends `/wp-json/wc/v3` automatically if absent. |
| **Header & WAF Compatibility** | Requests use HTTP Basic Auth (`Authorization: Basic ...`), `Accept: application/json`, and `User-Agent: MerchantOp-MCP-Connector/1.0`. Security plugins or WAFs must not block `Basic` auth or that User-Agent on `/wp-json/wc/v3/*`. |

> **Security Limitation (P5A-SEC-01 — SSRF & URL Validation):**
> MerchantOp enforces HTTPS for remote stores (`validate_store_url`), keeps TLS certificate verification enabled (`verify=True`), and disables HTTP redirects (`follow_redirects=False`). However, URL validation is syntactic only: there is no private-IP destination blocking and no DNS rebinding protection. Because `WOOCOMMERCE_STORE_URL` is strictly an operator-controlled server configuration value (never supplied by MCP callers or browser users), operators must configure only trusted, operator-controlled store domains. Private-IP blocking and DNS-rebinding hardening should be implemented before ever supporting arbitrary or user-supplied store URLs.

---

## 4. WordPress and WooCommerce Setup Instructions

1. Provision a disposable WordPress site (either a clean HTTPS staging host with a trusted CA certificate or a local `http://127.0.0.1:<port>` container with HTTPS redirects disabled).
2. Install and activate the **WooCommerce** plugin.
3. In WordPress Admin → **Settings → Permalinks**, select **Post name** (do **not** use "Plain" permalinks, which require query strings). Save changes.
4. Confirm the canonical store URL directly (for example with `curl -I https://<staging-host>/wp-json/wc/v3/` or `http://127.0.0.1:<port>/wp-json/wc/v3/`) returns HTTP `200`/`401` rather than `301`/`302`.
5. Use only synthetic/dummy store data—never import real customer names, emails, addresses, or payment records.

---

## 5. Sample Products and Test-Order Setup

Seed the following minimal synthetic fixtures in WooCommerce Admin before testing:

### Staging Product Fixtures

| Fixture | Required Settings | Purpose / Expected Assertions |
|---|---|---|
| **P1 — Normal In-Stock Product** *(Mandatory)* | Name e.g. `Staging Ceramic Mug`, SKU `STG-MUG-20`, Price `24.00`, `Manage stock?` checked (`manage_stock=true`), `Stock quantity = 20`, `Stock status = In stock` | Returned by `search_products` and `get_product`; **excluded** by `low_stock_products(threshold=5)` (`20 > 5`). |
| **P2 — Boundary Low-Stock Product** *(Mandatory)* | Name e.g. `Staging Matcha Whisk`, SKU `STG-WHISK-05`, Price `18.00`, `Manage stock?` checked (`manage_stock=true`), `Stock quantity = 5`, `Stock status = In stock` | **Included** by `low_stock_products(threshold=5)` because threshold comparison in `ProductService.find_low_stock_products` is inclusive (`qty <= threshold`). |
| **P3 — Out-of-Stock Managed Product** *(Mandatory)* | Name e.g. `Staging Kettle`, SKU `STG-KTL-00`, Price `49.00`, `Manage stock?` checked (`manage_stock=true`), `Stock quantity = 0`, `Stock status = Out of stock` | **Included** by both `low_stock_products(threshold=5)` and `low_stock_products(threshold=0)`; UI shows `Out of Stock` badge. |
| **P4 — Unmanaged Stock Product** *(Mandatory)* | Name e.g. `Staging Gift Guide`, SKU `STG-GUIDE`, Price `10.00`, `Manage stock?` unchecked (`manage_stock=false`), `Stock status = In stock` | Visible via `search_products` / `get_product` (`manage_stock=false`, `stock_quantity=null`), and **excluded** from `low_stock_products`. |
| **P5 — Variation-Only / Unspecified Stock** *(Optional)* | A variable product whose parent has `manage_stock=false` (while child variations hold stock), or a product with `manage_stock=true` and empty/`null` stock quantity | Verifies top-level scan exclusion (`raw.get("type") == "variation"` and `stock_quantity is None` skipped cleanly in `ProductService`). |

### Staging Order Fixtures

| Fixture | Required Settings | Purpose / Expected Assertions |
|---|---|---|
| **O1 — Processing Order** *(Mandatory)* | Status `Processing`, currency `USD`, synthetic guest/test customer, at least 1 line item referencing **P1** (e.g., quantity `2`), non-empty synthetic billing/shipping fields | Verifies `list_orders`, `list_orders(status="processing")`, `get_order(id)`, `@computed_field line_items_count` (`2`), and explicit stripping of email/phone/billing/shipping PII. |
| **O2 — Completed Order** *(Mandatory)* | Status `Completed`, currency `USD`, at least 2 line items referencing **P1** and **P2** | Verifies `list_orders(status="completed")`, multi-item `line_items_count` summation, normalized `OrderLineItem` links, and dashboard recent snapshot. |
| **O3 — Empty Search / Additional Status** *(Optional)* | e.g., an `On hold` order or nonexistent search query | Confirms empty-result pagination metadata (`total_items`, `total_pages`) and status filtering. |

> **Seeded Fixtures Required for Meaningful Verification:** An empty WooCommerce store can return empty arrays that satisfy basic pagination metadata checks without proving order normalization, PII stripping, or low-stock filtering. Seeded synthetic fixtures **P1–P4** and **O1–O2** are required for meaningful functional integration verification.

---

## 6. Read-Only REST API Key Generation Instructions

1. In WordPress Admin, navigate to **WooCommerce → Settings → Advanced → REST API**.
2. Click **Add key**.
3. Enter a descriptive label (e.g., `MerchantOp Staging Read-Only`).
4. Select an Administrator or Shop Manager staging user.
5. Set **Permissions** strictly to **`Read`** *(never `Read/Write` or `Write`)*.
6. Click **Generate API key**.
7. Copy the generated **Consumer key** (`ck_...`) and **Consumer secret** (`cs_...`) directly into your local untracked `backend/.env` file only.

---

## 7. Exact Environment Variable Names and File Locations

MerchantOp separates environment handling across execution modes:

1. **Local non-Docker execution (current staging workflow):** Backend configuration resolves from **`backend/.env`** (`BACKEND_ROOT / ".env"` in `backend/app/config.py`), and Next.js server configuration resolves from **`frontend/.env`**.
2. **Current `docker-compose.yml` limitation:** The current `docker-compose.yml` only forwards `${WOOCOMMERCE_STORE_URL}`, `${WOOCOMMERCE_CONSUMER_KEY}`, and `${WOOCOMMERCE_CONSUMER_SECRET}` into the `backend` service environment and defines no `environment:` keys for `frontend`. It does **not** forward all `MERCHANTOP_*` backend or frontend settings (such as `MERCHANTOP_MCP_API_KEY`, `MERCHANTOP_INTERNAL_API_KEY`, or frontend session settings) automatically.
3. **Future Phase 7 deployment configuration:** Root `.env.example` documents the combined variables intended for full Docker Compose hardening and container deployment in Phase 7.

### Backend (`backend/.env` — Reference: `backend/.env.example`)

| Variable | Req (Startup / Ready) | Req (Live Test) | Secret | Purpose |
|---|---|---|---|---|
| `WOOCOMMERCE_STORE_URL` | Ready (`503` if invalid) | Yes | No | Canonical store base URL (`https://...` or `http://localhost` / `127.0.0.1` / `[::1]`) |
| `WOOCOMMERCE_CONSUMER_KEY` | Ready (`503` if empty) | Yes | **Yes** | WooCommerce REST API `Read` Consumer Key (`ck_...`) |
| `WOOCOMMERCE_CONSUMER_SECRET` | Ready (`503` if empty) | Yes | **Yes** | WooCommerce REST API `Read` Consumer Secret (`cs_...`) |
| `WOOCOMMERCE_TIMEOUT_SECONDS` | Optional (`10`) | Optional | No | Per-attempt read timeout in seconds |
| `WOOCOMMERCE_MAX_RETRIES` | Optional (`3`) | Optional | No | Bounded transient `GET` retry count (`0..5`) |
| `MERCHANTOP_RATE_LIMIT_REQUESTS` | Optional (`100`) | Optional | No | Sliding-window max requests per client IP |
| `MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS` | Optional (`60`) | Optional | No | Sliding-window duration in seconds |
| `MERCHANTOP_MCP_API_KEY` | Ready (`503`); MCP (`401`) | For `/mcp` & UI `/mcp` probe | **Yes** | Primary Bearer token protecting `/mcp` |
| `MERCHANTOP_MCP_API_KEY_SECONDARY` | Optional (`""`) | Optional | **Yes** | Secondary Bearer token for zero-downtime rotation |
| `MERCHANTOP_INTERNAL_API_KEY` | Ready (`503`); `/api/*` (`401`) | For `/api/*` & UI | **Yes** | Shared server-to-server `X-Internal-API-Key` |
| `MERCHANTOP_TRUSTED_PROXIES` | Optional (`""`) | Optional | No | Trusted reverse-proxy IP/CIDR allowlist for `X-Forwarded-For` |
| `MERCHANTOP_MCP_ALLOWED_HOSTS` | Required (default local) | For `/mcp` | No | `TransportSecuritySettings` Host allowlist |
| `MERCHANTOP_MCP_ALLOWED_ORIGINS` | Required (default local) | For `/mcp` | No | `TransportSecuritySettings` Origin allowlist |
| `*_FILE` overrides | Optional (`""`) | Optional | Path | `WOOCOMMERCE_CONSUMER_KEY_FILE`, `WOOCOMMERCE_CONSUMER_SECRET_FILE`, `MERCHANTOP_MCP_API_KEY_FILE`, `MERCHANTOP_MCP_API_KEY_SECONDARY_FILE`, `MERCHANTOP_INTERNAL_API_KEY_FILE` (direct env vars take precedence) |

### Frontend (`frontend/.env` — Reference: `frontend/.env.example`)

| Variable | Req (Login / UI) | Secret | Purpose |
|---|---|---|---|
| `BACKEND_URL` | Yes (default `http://127.0.0.1:8000`) | No | Server-side Next.js -> FastAPI URL |
| `MERCHANTOP_INTERNAL_API_KEY` | Yes (must match `backend/.env`) | **Yes** | Server-only header sent as `X-Internal-API-Key` |
| `MERCHANTOP_ADMIN_PASSWORD_HASH` | Yes (for `/login`) | **Yes** | `v1$scrypt$...` hash from `node scripts/hash-password.mjs` |
| `MERCHANTOP_SESSION_SECRET` | Yes (`>= 32` chars) | **Yes** | Primary HMAC-SHA256 cookie signing key |
| `MERCHANTOP_SESSION_SECRET_SECONDARY` | Optional (`""`) | **Yes** | Secondary verification key for cookie rotation |
| `MERCHANTOP_SESSION_TTL_SECONDS` | Optional (`28800`) | No | Session TTL in seconds (`60..2592000`) |
| `MERCHANTOP_COOKIE_SECURE` | Optional (`true` in prod) | No | Set `false` strictly for local `http://localhost` testing |
| `MERCHANTOP_TRUST_PROXY_HEADERS` | Optional (`false`) | No | Must pair with `MERCHANTOP_PUBLIC_ORIGIN` + `MERCHANTOP_TRUSTED_PROXIES` |
| `MERCHANTOP_TRUSTED_PROXIES` | Required if trust enabled | No | Proxy IP/CIDR allowlist for client IP extraction |
| `MERCHANTOP_PUBLIC_ORIGIN` | Required if trust enabled | No | Canonical `http(s)://...` origin enforced by CSRF |

> **Never** place any secret into `NEXT_PUBLIC_*` variables or `frontend/.env` WooCommerce fields. WooCommerce credentials belong **only** in `backend/.env`.

---

## 8. Safe Local Environment Configuration Instructions

1. Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env`.
2. Generate high-entropy tokens locally (never commit or paste into logs):
   ```powershell
   # Generate random 32-byte hex tokens (run separately for MCP, Internal, and Session secrets)
   python -c "import secrets; print(secrets.token_hex(32))"

   # Generate dashboard admin password hash
   cd frontend
   node scripts/hash-password.mjs
   ```
3. Populate matching `MERCHANTOP_INTERNAL_API_KEY` values in `backend/.env` and `frontend/.env`.
4. Populate `WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, and `WOOCOMMERCE_CONSUMER_SECRET` in `backend/.env` only.

---

## 9. Git-Ignore and Credential Protection Instructions

- Verify `.env` files are excluded before running `git status`:
  - Root `.gitignore` ignores `.env` and `.env.*` (allowing `!.env.example`).
  - `frontend/.gitignore` ignores `.env*` (allowing `!.env.example`).
- Verify tracked env templates with:
  ```powershell
  git ls-files "*.env*"
  ```
  Only `.env.example`, `backend/.env.example`, and `frontend/.env.example` should ever be tracked.
- Never commit `.env` files, paste `ck_`/`cs_` tokens into issues/screenshots/AI prompts, or print `backend/.env` contents to shared terminals.

---

## 10. Live-Test Prerequisites & Phase 5A-1 Environment Isolation

Before future live testing against an authorized staging store:
1. Ensure a disposable staging store is online and seeded per **Sections 4–6** (including **P1–P4** and **O1–O2**).
2. Populate valid `WOOCOMMERCE_*` credentials in `backend/.env` (or OS environment).
3. **Environment Isolation Behavior (Phase 5A-1 Implemented & Verified PASS):**
   - Phase 5A-1 remediation is implemented in `backend/tests/conftest.py` (`configure_test_environment()`) and `backend/tests/test_live_woocommerce.py` (`resolve_live_settings()`), and was independently verified **PASS**.
   - **Default / offline mode:** Whenever `WOOCOMMERCE_LIVE_TEST` is not the exact string `"1"`, `configure_test_environment()` injects deterministic dummy `WOOCOMMERCE_*` defaults so local `.env` or ambient settings cannot accidentally trigger live requests during offline unit/integration runs.
   - **Explicit live opt-in mode:** When `WOOCOMMERCE_LIVE_TEST="1"`, `conftest.py` preserves explicitly configured staging variables and allows `Settings` to load `backend/.env` (with OS environment variables taking precedence). `resolve_live_settings()` validates the resulting URL and credentials fail-closed (rejecting missing values, dummy offline values, and invalid configurations) before `WooCommerceClient` is constructed.
   - **Current verification status:** Actual live WooCommerce execution remains **NOT VERIFIED** because no external staging store has been contacted.
   - *(Note: Running `uvicorn app.main:app` for FastAPI + Next.js diagnostics does **not** load `tests/conftest.py` and reads `backend/.env` directly.)*

---

## 11. Future Live-Test Execution Command

Once an authorized staging store is seeded and staging credentials are configured in `backend/.env` (or OS environment):

```powershell
cd C:\MerchantOp\backend
$env:WOOCOMMERCE_LIVE_TEST="1"
.\.venv\Scripts\python.exe -m pytest -v -m live
```

To restore default offline test mode in the same shell:

```powershell
Remove-Item Env:WOOCOMMERCE_LIVE_TEST -ErrorAction SilentlyContinue
```

---

## 12. Test Collection, Expected Assertions & Empty-Store Limitations

Verify collection safely without running live requests:

```powershell
cd C:\MerchantOp\backend
.\.venv\Scripts\python.exe -m pytest --collect-only -m live -q
```

Latest Phase 5A verification results (reflective of that verification run, not a permanent guarantee):
- Live collection: `tests/test_live_woocommerce.py::test_live_woocommerce_read_only_contract` (`1/177` collected; `176` non-live tests deselected; zero executed).
- Offline backend `pytest`: `176 passed, 1 deselected`.
- Backend `ruff check .`: all checks passed.
- Backend `black --check .`: `42` files unchanged.
- Backend `mypy .`: no issues found in `42` source files.

What `test_live_woocommerce_read_only_contract` executes (strictly read-only `GET` requests):
1. `OrderService(client).list_orders(page=1, per_page=5)` → `GET <base_url>/orders?page=1&per_page=5`, asserting `orders.page == 1`.
2. `ProductService(client).list_products(page=1, per_page=5)` → `GET <base_url>/products?page=1&per_page=5`, asserting `products.page == 1`.
3. `ProductService(client).find_low_stock_products(threshold=5)` → `GET <base_url>/products?page=1..N&per_page=50`, asserting `low_stock.scanned_pages <= 5`.

> **Empty-Store Limitation Warning:**
> An empty WooCommerce store can technically satisfy basic assertions such as `orders.page == 1`, `products.page == 1`, and `low_stock.scanned_pages <= 5` while returning empty result arrays (`[]`). Therefore:
> - A passing live test against an empty store does **not** prove meaningful order normalization.
> - It does **not** establish product stock filtering correctness against representative data.
> - It does **not** validate meaningful order retrieval or PII handling.
> - Seeded staging fixtures **P1–P4** and **O1–O2** (Section 5) are required for meaningful integration verification.

---

## 13. Connection Diagnostics Instructions

After starting both servers locally (`uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1` in `backend/` and `npm run dev` in `frontend/`):

1. Open `http://localhost:3000/login` and sign in with your configured administrator password.
2. Inspect **Connection Diagnostics** on `/` or `/security`:
   - **Backend Liveness (`/health`):** Expected `Reachable` (`HTTP 200`).
   - **Backend Readiness (`/ready`):** Expected `Ready` (`HTTP 200`) once `WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, `MERCHANTOP_MCP_API_KEY`, and `MERCHANTOP_INTERNAL_API_KEY` validate cleanly (local config check only).
   - **WooCommerce Store Connectivity (`/api/orders?page=1&per_page=1`):** Expected `Connected` (`HTTP 200`). If `Backend Auth Failed` appears (`HTTP 401`), align `MERCHANTOP_INTERNAL_API_KEY` across `backend/.env` and `frontend/.env`; if `Auth Failed` appears (`HTTP 502`), verify WooCommerce keys and WAF permissions.
   - **MCP Streamable HTTP (`/mcp`):** Expected `Authentication Required` (`HTTP 401`, confirming `/mcp` is mounted and protected; token validity must be verified with an authenticated MCP client).
3. Browse `/orders`, `/orders/<id>`, `/products`, `/products/<id>`, and `/products/low-stock` to confirm synthetic fixtures render cleanly with PII stripped.

---

## 14. Troubleshooting

| Symptom | Root Cause | Resolution |
|---|---|---|
| `503 CONFIGURATION_ERROR`: `"WooCommerce store URL must use HTTPS in production..."` | Non-local `http://` URL or invalid scheme | Configure canonical `https://` staging URL (or exact `http://localhost` / `127.0.0.1` / `[::1]`) |
| `503 CONFIGURATION_ERROR`: `"WooCommerce store URL returned an HTTP redirect..."` | `WOOCOMMERCE_STORE_URL` issues a `301`/`302`/`308` redirect (e.g., `example.com` → `www.example.com`) | Check `curl -I <url>/wp-json/wc/v3/orders` and configure the final canonical host/protocol directly |
| `502 UPSTREAM_UNAVAILABLE` (DNS / TLS) | Staging DNS fails to resolve or TLS certificate is self-signed/untrusted | Verify public/local DNS and valid CA-signed TLS certificate on the staging host |
| `502 UPSTREAM_AUTH_FAILED` | WooCommerce returned `401` | Regenerate `Read` REST API keys in WooCommerce or confirm `Authorization` headers are forwarded by Apache/Nginx (PHP `HTTP_AUTHORIZATION`) |
| `502 UPSTREAM_ACCESS_DENIED` | WooCommerce/WAF returned `403` | Ensure REST API user is Admin/Shop Manager and WAF allows `User-Agent: MerchantOp-MCP-Connector/1.0` |
| `401` `Backend Auth Failed` in Diagnostics | Frontend `MERCHANTOP_INTERNAL_API_KEY` mismatches backend | Set identical high-entropy `MERCHANTOP_INTERNAL_API_KEY` in `backend/.env` and `frontend/.env` |
| `404 NOT_FOUND` on `/wp-json/wc/v3/...` | Plain WordPress permalinks or disabled REST API | Set WordPress Permalinks to **Post name** and ensure WooCommerce plugin is active |
| `429 UPSTREAM_RATE_LIMIT` / `5xx` | Staging host throttling or transient upstream errors | `WooCommerceClient` performs bounded retries (up to `WOOCOMMERCE_MAX_RETRIES`, `Retry-After` capped at `10s`); lower request rate or upgrade staging tier |
| Missing `total_items` / `total_pages` | Reverse proxy/CDN stripping `X-WP-Total` or `X-WP-TotalPages` | Whitelist `X-WP-Total` and `X-WP-TotalPages` response headers; `per_page` is capped at `50` |
| Product missing from `/products/low-stock` | `manage_stock` is `false`, `type == "variation"`, `stock_quantity` is `None`/non-finite, `qty > threshold`, or product is beyond page 5 (`250` items) | Enable `Manage stock` at the top-level product with finite numeric quantity `<= threshold`; verify `scanned_items`/`truncated` banner |

---

## 15. API Credential Revocation and Sandbox Cleanup

After completing live staging verification:
1. In WordPress Admin → **WooCommerce → Settings → Advanced → REST API**, click **Revoke** on the MerchantOp staging key.
2. Delete synthetic staging orders and products, or destroy the disposable WordPress staging container/sandbox.
3. Clear staging credentials from local `backend/.env` (or delete temporary `.env` files if no longer needed) and unset `WOOCOMMERCE_LIVE_TEST` in your shell.
4. Confirm `git status --short` shows no untracked `.env` files or leaked secrets.

---

## 16. Verification Statement

**Live WooCommerce integration remains NOT VERIFIED.**
No live WooCommerce API has been contacted, and no staging verification pass may be claimed until authorized staging tests successfully execute against a real store.
