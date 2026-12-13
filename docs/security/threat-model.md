# Security Threat Model — MerchantOp

**Document Status:** Approved Design Baseline (Phase 1A)  
**Scope:** Stage A — Self-Hosted, Single-Merchant Deployment (`ADR-001`)  
**Methodology:** STRIDE (Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, Elevation of Privilege)

---

## 1. Assets, Entry Points, & Threat Actors

### Protected Assets
1. **WooCommerce Store Credentials:** `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET` (grant API access to the merchant's store).
2. **MerchantOp Access Secrets:** `MERCHANTOP_MCP_API_KEY`, `MERCHANTOP_INTERNAL_API_KEY`, dashboard auth secrets (`ADR-002`).
3. **Merchant Commerce Data:** Orders, line items, revenue totals, product catalog, SKUs, stock quantities.
4. **Customer PII (Excluded Asset):** Customer emails, phone numbers, billing/shipping addresses, payment tokens stored upstream in WooCommerce—must never cross into MerchantOp responses.
5. **Service Availability & Store Quota:** MerchantOp backend capacity and WooCommerce REST API rate-limit budget.

### Entry Points
- `POST / GET / DELETE /mcp` (Streamable HTTP MCP endpoint, port `8000`)
- `GET /api/*` (Controlled FastAPI REST bridge, port `8000`)
- `GET /health`, `GET /ready` (Unauthenticated probes, port `8000`)
- Next.js Dashboard routes (`/`, `/orders`, `/orders/[id]`, `/products`, `/products/[id]`, `/products/low-stock`, `/mcp-tools`, `/security`, port `3000`)

### Threat Actors
- **External Unauthenticated Attacker:** Scans exposed ports (`8000`, `3000`) or crafts cross-origin browser/rebinding requests.
- **Compromised / Over-eager AI Agent or Prompt Injection:** Attempts to invoke non-existent write tools, pass oversized payloads, inject arbitrary URLs/paths, or exfiltrate secrets/PII via tool arguments.
- **Malicious / Compromised Upstream WooCommerce Store or MITM:** Returns malformed JSON, giant payloads, redirects, or XSS payloads in product/order strings.
- **Misconfigured Operator / Insider:** Leaks `.env`, exposes backend directly without TLS/auth, or runs debug prints.

---

## 2. STRIDE Threat Evaluation (All 12 Required Scenarios)

### T-01: Unauthorized Merchant Data Access (Information Disclosure / Spoofing)
- **Severity:** Critical
- **Threat Description:** Unauthenticated callers access `/mcp` or `/api/*` directly to enumerate orders, revenue totals, and inventory levels. *(Verified active in Phase 0 baseline: zero auth checks exist on `/mcp` or `/api/*`.)*
- **Attack Path:** Attacker discovers exposed port `8000` (or `3000`) -> calls `POST /mcp` (`tools/list` + `tools/call`) or `GET /api/orders` -> reads store data.
- **Impact:** Full read disclosure of business order/inventory data; upstream quota exhaustion.
- **Mitigation:** Implement server-configured Bearer auth (`MERCHANTOP_MCP_API_KEY`) on `/mcp`, `X-Internal-API-Key` (`MERCHANTOP_INTERNAL_API_KEY`) on `/api/*`, and built-in signed HTTP-only session cookie authentication on the dashboard (`ADR-002`, `ADR-008`). Constant-time `hmac.compare_digest` verification before routing or session creation. Keep MerchantOp `401`/`403` distinct from upstream WooCommerce `401`/`403` (`502`).
- **Residual Risk:** Compromised static token grants full read access until rotated.
- **Required Test:** Integration tests proving requests without/with wrong tokens to `POST /mcp` and `GET /api/orders` return `401 Unauthorized` while `/health` returns `200`.

### T-02: Credential Theft (Information Disclosure)
- **Severity:** Critical
- **Threat Description:** `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, or `MERCHANTOP_INTERNAL_API_KEY` leaked via browser bundle, `NEXT_PUBLIC_*`, `localStorage`, error responses, or git commits.
- **Attack Path:** Developer puts key in `NEXT_PUBLIC_*`, or raw HTTP exception includes `Authorization` header / Basic Auth URL -> browser user or agent extracts `ck_`/`cs_`.
- **Impact:** Direct compromise of merchant WooCommerce store (potentially including write privileges if the merchant created a read/write WooCommerce key).
- **Mitigation:** Server-side environment loading only (`ADR-003`); `Authorization: Basic` header never placed in URL query strings; `frontend` container never receives `WOOCOMMERCE_*` env vars; `.env` strictly gitignored; sanitized error taxonomy strips exception internals.
- **Residual Risk:** Host-level root compromise or insecure `.env` file permissions on the host machine.
- **Required Test:** Static repo scan (`ck_`, `cs_`, `NEXT_PUBLIC_`), frontend build/source scan, and error-path tests asserting zero secret substrings in HTTP/MCP error payloads.

### T-03: Server-Side Request Forgery — SSRF (Elevation of Privilege / Information Disclosure)
- **Severity:** High
- **Threat Description:** Attacker or compromised config causes `WooCommerceClient` to send Basic Auth credentials or `GET` requests to internal metadata IPs (`169.254.169.254`), internal services, or plaintext `http://localhost.evil.com`. *(Verified in Phase 0: `woocommerce.py:30-32` uses `.startswith("http://localhost")` prefix match!)*
- **Attack Path:**
  1. Store URL set to `http://localhost.attacker.com` -> passes prefix check -> sends `Authorization: Basic ...` over plaintext HTTP to attacker server.
  2. Path argument `orders/../../wp-json/wp/v2/users` or `https://evil.com` injected into client/frontend URL template (`api.ts:28` lacks encoding/int validation).
  3. Upstream 301/302 redirect followed automatically to internal network endpoint.
- **Impact:** Theft of WooCommerce Basic Auth credentials; probing of internal host services.
- **Mitigation:**
  - Parse store URL with `urllib.parse.urlparse`; require `scheme == "https"` unless `scheme == "http"` AND `parsed.hostname in {"localhost", "127.0.0.1", "::1"}`.
  - Enforce `StrictInt` (`> 0`) on `order_id` and `product_id` at FastAPI, MCP, and frontend API helper (`api.ts`) boundaries so path traversal (`..` / `?`) is impossible.
  - Reject any path starting with `http` or containing `..` in `WooCommerceClient._request`; enforce `follow_redirects=False` and treat `3xx` redirects as `ConfigurationError` (`503`) so credentials are never forwarded across redirects (`ADR-006`).
- **Residual Risk:** Intentional misconfiguration of `WOOCOMMERCE_STORE_URL` to a valid HTTPS attacker domain by a host admin.
- **Required Test:** Unit tests verifying `http://localhost.evil.com`, `http://127.0.0.1.nip.io`, `http://169.254.169.254`, `https://evil.com`, `../users`, and `follow_redirects=False` are all blocked.

### T-04: Host-Header Validation & DNS Rebinding (Spoofing / Elevation of Privilege)
- **Severity:** High
- **Threat Description:** Malicious local webpage rebinds DNS or sends forged `Host` header to `127.0.0.1:8000/mcp` or production reverse proxy misroutes untrusted `Host` headers. *(Verified in Phase 0: `test_mcp_integration.py:14-16` disables `_validate_host` via monkeypatch.)*
- **Attack Path:** Victim runs MerchantOp locally -> visits malicious website -> DNS rebinding sends requests with `Host: attacker.com` to `127.0.0.1:8000/mcp`.
- **Impact:** Local MCP session access or host-poisoned link generation.
- **Mitigation:** Enable `TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=...)` driven by `MERCHANTOP_ALLOWED_HOSTS` (`ADR-004`), plus Bearer token authentication (`ADR-002`) so even DNS-rebound requests fail `401`. Remove test monkeypatch.
- **Residual Risk:** Overly broad wildcard (`*`) if an operator misconfigures `MERCHANTOP_ALLOWED_HOSTS`.
- **Required Test:** Real ASGI Streamable HTTP test without `_validate_host` monkeypatching confirming allowed hosts succeed and invalid `Host` headers receive `421`.

### T-05: Customer PII Exposure (Information Disclosure)
- **Severity:** High
- **Threat Description:** Customer emails, phone numbers, physical addresses, IP addresses, or gateway tokens leak through `/mcp` or `/api/*`.
- **Attack Path:** WooCommerce `/orders` returns `billing`, `shipping`, `meta_data`, `customer_ip_address` -> raw dict returned or extra fields serialized.
- **Impact:** Privacy breach (GDPR/DPDP violation) and exposure of sensitive merchant customer records to LLM context/logs.
- **Mitigation:** Pydantic `Order`, `OrderSummary`, `OrderLineItem`, `Product`, and `ProductSummary` enforce `ConfigDict(extra="ignore")` at the Service Layer; normalized models omit `billing`, `shipping`, `email`, `phone`, `address_*`, `meta_data`, and `customer_ip_address`.
- **Residual Risk:** If a merchant manually embeds PII into a product `name` or `line_items.name`, that string passes through as product title.
- **Required Test:** Model and E2E MCP/API tests passing full realistic WooCommerce order payloads containing `billing`, `shipping`, `email`, `phone`, and `meta_data`, asserting none appear in serialized HTTP or MCP JSON.

### T-06: MCP Tool Abuse & Scope Bypass (Elevation of Privilege / Tampering)
- **Severity:** High
- **Threat Description:** Agent attempts to mutate store state, call undocumented tools, bypass pagination caps (`per_page=10000`), or trigger regex/query DoS via unbounded strings.
- **Attack Path:** Prompt injection instructs agent to call `delete_order`, pass `per_page=9999`, `threshold=999999`, `order_id="1;DROP"`, or `search` of 100 KB.
- **Impact:** Store modification (if write existed) or WooCommerce CPU/memory exhaustion.
- **Mitigation:** Static registry of exactly 5 read-only tools (`ToolAnnotations(readOnlyHint=True)`); `WooCommerceClient._request` hard-blocks non-`GET`; `StrictInt` + `ge=1, le=50` on `per_page`, `0..100` on `threshold`, `max_length=100` on `search`/`query`, regex-validated `status`.
- **Residual Risk:** Valid high-frequency read calls within rate limits can still inspect read-only store data (mitigated by auth + rate limits).
- **Required Test:** `tools/list` exact-5 assertion, non-`GET` rejection test, `StrictInt` float/string rejection, and boundary tests (`per_page=51`, `threshold=101`, `len(search)=101`).

### T-07: API & MCP Flooding (Denial of Service)
- **Severity:** Medium
- **Threat Description:** Automated burst of requests to `/mcp` or `/api/*` exhausts backend workers, memory (`StreamableHTTPSessionManager` sessions), or WooCommerce API quotas. *(Verified in Phase 0: `/api/*` is currently NOT rate-limited, and `_history` never evicts old IPs.)*
- **Attack Path:** Caller floods `GET /api/products/low-stock` or `POST /mcp` -> triggers repeated upstream WooCommerce calls or grows `_history` dict unboundedly.
- **Impact:** Backend unavailability or WooCommerce store 429 lockout for real shoppers.
- **Mitigation:** Pure ASGI sliding-window rate limiter covering both `/mcp` and `/api/*` (exempting `/health` & `/ready`), periodic stale-IP eviction + `max_sessions` cap on MCP session manager, bounded low-stock page scans (`ADR-007`), and authentication before heavy service execution.
- **Residual Risk:** Distributed DDoS across many IPs on a single-host deployment requires upstream WAF/reverse-proxy rate limiting.
- **Required Test:** Rate-limit tests verifying 429 on `/mcp` and `/api/*` over limit, window recovery, `/health` exemption, and key eviction.

### T-08: Cross-Origin Access & CSRF (Spoofing / Elevation of Privilege)
- **Severity:** Medium
- **Threat Description:** Malicious third-party origin attempts browser-based calls to backend `/api/*`, `/mcp`, or Next.js Server Actions.
- **Attack Path:** Logged-in operator visits evil site -> evil JS submits form/fetch to `http://localhost:3000` or `http://localhost:8000/api/orders`.
- **Impact:** Unauthorized read via ambient browser session or unauthorized UI action.
- **Mitigation:** Restrictive CORS (no `Access-Control-Allow-Origin: *` with credentials; disabled by default on `/api/*`), `TransportSecuritySettings.allowed_origins` on `/mcp`, Next.js Server Actions same-origin checks + UI auth session `SameSite=Lax`/`Strict`, and required `X-Internal-API-Key` header on `/api/*`.
- **Residual Risk:** Localhost browser-to-localhost-UI without TLS relies on `SameSite` + origin checks.
- **Required Test:** Cross-origin `OPTIONS`/`GET` tests verifying disallowed origins receive no permissive CORS headers and fail auth.

### T-09: Container & Network Exposure (Information Disclosure / Elevation of Privilege)
- **Severity:** Medium
- **Threat Description:** Containers run as `root`, bind internal backend port `8000` publicly without TLS/proxy, or leak `.env`/build artifacts. *(Verified in Phase 0: Dockerfiles do not exist yet.)*
- **Attack Path:** Unhardened Docker Compose exposes `backend:8000` directly to `0.0.0.0` in plain HTTP; container escape runs as UID 0.
- **Impact:** Plaintext interception of `Authorization: Bearer` tokens and `ck_`/`cs_` exposure if container compromised.
- **Mitigation:** Non-root user in `backend/Dockerfile` and `frontend/Dockerfile`; reverse proxy TLS termination documented in topology; `backend` only exposed to internal bridge network when frontend-only or proxied behind TLS when `/mcp` is external.
- **Residual Risk:** Operators ignoring TLS termination instructions in production.
- **Required Test:** Container build & inspection check (`USER` non-root, `docker compose config`, healthcheck verification in Phase 7).

### T-10: Secret Leakage in Logs (Information Disclosure / Repudiation)
- **Severity:** Medium
- **Threat Description:** Debug `print()` statements, exception tracebacks, or verbose HTTP client logs dump `Authorization: Basic ...`, Bearer tokens, or WooCommerce URLs to stdout/log aggregators.
- **Attack Path:** Unhandled `httpx` exception string includes request headers/URL, or developer adds `print(settings)`.
- **Impact:** Log-store compromise exposes store credentials.
- **Mitigation:** Structured JSON ASGI logging emits only `time`, `level`, `request_id`, `path`, `method`, `status`, `duration_s`; `httpx` exceptions are caught and re-raised as `WooCommerceError` with static safe messages; zero `print()` statements allowed.
- **Residual Risk:** Framework-level startup crash before logging handler attaches if syntax/import error occurs.
- **Required Test:** Log capture (`caplog`) tests across auth failure, upstream 401/500, and normal `/mcp` + `/api/*` requests asserting absence of secrets, `Authorization`, and `ck_`/`cs_`.

### T-11: Malicious or Malformed WooCommerce Responses (Tampering / XSS / DoS)
- **Severity:** High
- **Threat Description:** Upstream store (or compromised plugin) returns invalid JSON, wrong JSON types (e.g., list instead of dict, `line_items: null`), huge response bodies, or HTML/JS `<script>` inside product fields. *(Verified in Phase 0: `products/[id]/page.tsx:83` uses `dangerouslySetInnerHTML`, and `orders.py:14,27` crashes on `None`/invalid schema!)*
- **Attack Path:** WooCommerce returns `<img src=x onerror=alert(1)>` in `description`, or returns `{"unexpected": true}` for `/orders/1` -> frontend executes XSS or backend crashes with 500 `ValidationError`.
- **Impact:** Stored XSS in operator browser; backend HTTP 500 tracebacks.
- **Mitigation:** Remove `product.description` and `dangerouslySetInnerHTML` completely (`ADR-005`); guard `line_items` nullability and wrap Pydantic `ValidationError` into `InvalidResponseError` (`502`); bound response handling/timeouts in `WooCommerceClient`.
- **Residual Risk:** Excessively huge 200 OK JSON payloads before memory limits if upstream is malicious (bounded by upstream `per_page<=50` and client read timeout).
- **Required Test:** Service & API tests with `None`, non-dict JSON, missing required fields, and `<script>` strings in `name`, verifying `502` on malformed schema and React auto-escaping on UI.

### T-12: Authentication & Rate-Limit Bypass via Path/Method Quirks (Elevation of Privilege)
- **Severity:** High
- **Threat Description:** Trailing slashes (`/mcp/`, `/mcp/mcp`), HTTP method variations (`GET`/`DELETE`), `Mcp-Session-Id` reuse without Bearer header, or `X-Forwarded-For` spoofing bypass auth or rate limits.
- **Attack Path:** Attacker obtains or guesses `Mcp-Session-Id` and sends `POST /mcp` without `Authorization`, or spoofs `X-Forwarded-For: 1.2.3.4` to reset rate-limit bucket, or hits `/api/orders/` vs `/api/orders`.
- **Impact:** Session hijacking or unlimited brute-force/scraping.
- **Mitigation:** Pure ASGI auth middleware inspects exact normalized prefix (`/mcp` and `/api`) on *every* HTTP method (`POST`, `GET`, `DELETE`) regardless of `Mcp-Session-Id`; rate limiter defaults to socket peer IP (`client.host`) and ignores `X-Forwarded-For` unless `client.host` matches an explicitly configured IP/CIDR in `MERCHANTOP_TRUSTED_PROXIES` (in which case it extracts the right-most untrusted hop from `X-Forwarded-For`, stripping trusted proxy hops right-to-left).
- **Residual Risk:** Behind an unconfigured reverse proxy (`MERCHANTOP_TRUSTED_PROXIES=""`), all external clients share the proxy's `client.host` rate-limit bucket until the proxy IP/CIDR is configured.
- **Required Test:** Tests sending `Mcp-Session-Id` without `Authorization: Bearer` (expect `401`), spoofed `X-Forwarded-For` ignored when `MERCHANTOP_TRUSTED_PROXIES` is empty or peer is untrusted, right-most untrusted IP selection when peer is in `MERCHANTOP_TRUSTED_PROXIES`, and trailing-slash/method checks.
