# ADR-002: Authentication and Authorization

## 1. Status
Accepted (Phases 2A, 3, & 4 Implemented: `/mcp` Bearer auth + rotation, `/api/*` `X-Internal-API-Key`, `MERCHANTOP_TRUSTED_PROXIES`, and built-in signed HTTP-only dashboard cookie auth in Next.js 16 `proxy.ts` + server-side `getCurrentSession()` / `requirePageSession()`)

## 2. Context
Phase 0 audit verified that currently neither `/mcp` ([main.py](file:///c:/MerchantOp/backend/app/main.py#L106)) nor `/api/*` ([router.py](file:///c:/MerchantOp/backend/app/api/router.py#L12-L75)) enforces any caller authentication. Any client reaching port `8000` (or `3000`) can query merchant orders, line items, and stock data anonymously. Simultaneously, `FastMCP` enables `TransportSecurityMiddleware` (`host="127.0.0.1"`), which blocks non-localhost `Host` headers unless configured.

## 3. Problem
How should MerchantOp authenticate and authorize:
1. External MCP clients / Agent Studio connecting to `/mcp`?
2. Internal Next.js Server Components/Actions calling FastAPI `/api/*`?
3. Human operators accessing the Next.js dashboard on port `3000`?
while keeping Stage A self-hosted deployment simple (no database) and ensuring CORS is never treated as an authentication mechanism?

## 4. Options Considered

### Option A: Unauthenticated Network-Only Isolation + CORS
- Rely solely on firewall/VPC rules and CORS.
- **Rejected:** Violates defense in depth; any misconfigured port bind or SSRF/proxy forward leaks store data; CORS is a browser-only policy and provides zero protection against direct HTTP/curl/MCP clients.

### Option B: Full OAuth 2.1 Authorization Server + User Database
- Embed an OAuth provider and user table inside FastAPI.
- **Rejected for Stage A:** Over-engineered for a single-merchant self-hosted connector (`ADR-001`), adds stateful persistence/DB complexity without justification.

### Option C: Server-Configured Token Auth for `/mcp` & `/api/*` + Built-In Dashboard Session Auth
- **MCP Endpoint (`/mcp`):** Require `Authorization: Bearer <token>` validated against server-configured `MERCHANTOP_MCP_API_KEY` (and optional `MERCHANTOP_MCP_API_KEY_SECONDARY` for zero-downtime key rotation) using constant-time `hmac.compare_digest`.
- **Backend REST Bridge (`/api/*`):** Require `X-Internal-API-Key` (distinct from the MCP Bearer key) validated against `MERCHANTOP_INTERNAL_API_KEY` shared solely server-side between Next.js server and FastAPI.
- **Dashboard UI (`Next.js`):** Protect browser access with **built-in server-side authentication** using `MERCHANTOP_ADMIN_PASSWORD_HASH` (`v1$scrypt` verified via Node `crypto.scryptSync` + `timingSafeEqual`), an HMAC-SHA256 signed HTTP-only session cookie (`MERCHANTOP_SESSION_SECRET`, optional `MERCHANTOP_SESSION_SECRET_SECONDARY` rotation), `Secure` flag in production, `SameSite=Lax`, explicit session expiry (`MERCHANTOP_SESSION_TTL_SECONDS`, default `28800`), `/login`, `POST /api/auth/login`, `POST /api/auth/logout`, bounded in-process failed-login throttling, and CSRF `Origin`/`Host` validation. Reverse-proxy Basic/SSO authentication remains an alternative deployment option.
- **Probes (`/health`, `/ready`):** Remain unauthenticated (returning only health/readiness status, zero merchant data) so Docker/orchestrator healthchecks work without secrets.

## 5. Decision
Adopt **Option C**:
1. Protect `/mcp` with server-configured Bearer API-key authentication (`MERCHANTOP_MCP_API_KEY` and optional `MERCHANTOP_MCP_API_KEY_SECONDARY` for rotation).
2. Protect `/api/*` with a separate server-to-server secret (`MERCHANTOP_INTERNAL_API_KEY`), never exposed to the browser or `NEXT_PUBLIC_*`.
3. Protect the human-facing Next.js dashboard with **built-in signed HTTP-only session cookie authentication** (server-configured password, session expiry, `Secure` in production, `SameSite=Lax`, CSRF Origin verification, and session secret rotation; zero plaintext credentials or `localStorage` usage). Reverse-proxy Basic/SSO auth is documented as an alternative deployment option (`docs/deployment/self-hosted.md`).
4. Keep `/health` and `/ready` unauthenticated and strictly free of secrets/store data.
5. Keep upstream WooCommerce `401`/`403` errors (`502 UPSTREAM_AUTH_FAILED` / `UPSTREAM_ACCESS_DENIED`) strictly distinct from MerchantOp's own client `401`/`403` responses (`ADR-005`).
6. Configure restrictive CORS (disabled by default for `/api/*`; explicit `allowed_origins` only when needed—never relying on CORS for auth).
7. **Safe Local Development Behavior (Fail-Closed Defaults Preserved):** Both production and local environments remain **strictly fail-closed** by default—unset `MERCHANTOP_MCP_API_KEY` or `MERCHANTOP_INTERNAL_API_KEY` rejects requests (`401`/`503`) and never falls back to open unauthenticated access. Local development convenience is provided through documented 1-command token generation in gitignored `.env` files and deterministic `conftest.py` test fixtures—never through insecure bypass switches in production code.
8. **Trusted Proxy Policy for Rate Limiting (`MERCHANTOP_TRUSTED_PROXIES`):**
   - Optional `MERCHANTOP_TRUSTED_PROXIES` (comma-separated IPs/CIDRs parsed via `ipaddress.ip_network`, default `""`).
   - When empty (default) or when the immediate socket peer IP (`client.host`) is not in `MERCHANTOP_TRUSTED_PROXIES`, **ignore `X-Forwarded-For`** completely and rate-limit strictly by socket peer IP.
   - When `client.host` is inside `MERCHANTOP_TRUSTED_PROXIES`, parse `X-Forwarded-For` right-to-left, stripping known trusted proxy hops and selecting the right-most untrusted client IP (preventing left-most header spoofing).

## 6. Rationale
- **MCP Client Compatibility:** Standard MCP Streamable HTTP clients (including Agent Studio and Python `mcp.client.streamable_http` via `httpx` headers) natively support `Authorization: Bearer <token>`.
- **Privilege Separation:** Compromising or rotating the external MCP agent token does not break internal Next.js-to-FastAPI communication, and vice versa.
- **Zero-Database Rotation & Revocation:** Supporting a comma-separated key list (or primary + secondary key env vars) allows operators to add a new key, update Agent Studio, and remove the old key in two env reloads with zero downtime; removing a key immediately revokes it.
- **Fail-Closed Posture:** If `MERCHANTOP_MCP_API_KEY` or `MERCHANTOP_INTERNAL_API_KEY` is unset, `/mcp` and `/api/*` reject requests (`401`/`503`) rather than silently running open in any environment.
- **Anti-Spoof IP Resolution:** Ignoring `X-Forwarded-For` by default and stripping trusted proxies right-to-left ensures attackers cannot rotate fake `X-Forwarded-For` headers to bypass rate limits.

## 7. Trade-offs
- Static Bearer keys lack per-user RBAC granularity or short-lived automatic JWT expiry; operators must protect `.env`/secrets and rotate keys manually on schedule or compromise.
- Requires one extra shared env var (`MERCHANTOP_INTERNAL_API_KEY`) configured across both `backend` and `frontend` services.

## 8. Security Implications
- **Constant-Time Verification:** All token comparisons MUST use `hmac.compare_digest` to avoid timing side channels.
- **Session Hijacking Prevention on `/mcp`:** `Mcp-Session-Id` alone does not bypass Bearer token checks—every HTTP request (`POST`, `GET`, `DELETE`) to `/mcp` must carry a valid `Authorization: Bearer` header.
- **No Secret Leakage:** Auth failures return generic `401 Unauthorized` (`{"code": "UNAUTHORIZED", "message": "Authentication required."}`) with `WWW-Authenticate: Bearer` on `/mcp`, never echoing expected or supplied tokens.
- **CORS Non-Reliance:** Security boundaries never depend on `Origin` headers alone for access control.

## 9. Consequences
- `Settings` will add `merchantop_mcp_api_key`, `merchantop_mcp_api_key_secondary`, `merchantop_internal_api_key`, and dashboard auth config.
- `frontend/src/lib/api.ts` will attach `X-Internal-API-Key` solely on server-side `fetch()` calls.
- `docs/agent-studio.md` and `README.md` will be updated in Phase 3/5 to document `Authorization: Bearer <token>` configuration.

## 10. Acceptance Criteria
1. Requests to `POST /mcp` without a valid Bearer token return `401 Unauthorized`, regardless of `Mcp-Session-Id` or empty server token config (fail-closed).
2. Requests to `GET /api/*` without a valid `X-Internal-API-Key` return `401 Unauthorized`.
3. `GET /health` and `GET /ready` return without auth headers and expose zero merchant data or secrets.
4. Token rotation works by supplying two keys in config, validating both, and confirming immediate rejection once the old key is removed.
5. `curl` / `httpx` tests confirm cross-origin requests without valid tokens are rejected even if an `Origin` header is spoofed.
6. With `MERCHANTOP_TRUSTED_PROXIES=""` (default), spoofed `X-Forwarded-For` headers are ignored and socket peer IP governs rate limiting; when `MERCHANTOP_TRUSTED_PROXIES` matches the peer proxy CIDR, right-most untrusted IP from `X-Forwarded-For` is extracted safely.
