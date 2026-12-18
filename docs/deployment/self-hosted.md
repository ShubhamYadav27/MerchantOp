# Self-Hosted Single-Merchant Deployment Guide — MerchantOp

**Document Status:** Phase 1B Target Operations Specification (`ADR-001`, `ADR-009`)  
**Deployment Scope:** One independent MerchantOp stack per WooCommerce store.

> **Important Status Notice (Baseline vs. Planned Target):**  
> This guide documents the **target Stage A deployment architecture** defined in Phase 1 (`ADR-001` through `ADR-010`). Through **Phase 4**, backend Bearer auth on `/mcp`, `X-Internal-API-Key` on `/api/*`, `MERCHANTOP_TRUSTED_PROXIES`, `MERCHANTOP_MCP_ALLOWED_HOSTS` / `MERCHANTOP_MCP_ALLOWED_ORIGINS`, canonical `/mcp` routing, structured MCP outputs + `ToolError`, `*_FILE` secrets, `/ready`, `follow_redirects=False`, bounded `GET` retries, `LowStockResponse` (`int | float | None`), AND Next.js signed HTTP-only cookie dashboard auth (`MERCHANTOP_ADMIN_PASSWORD_HASH`, `MERCHANTOP_SESSION_SECRET`), CSRF validation, strict TypeScript/XSS removal, and Connection Diagnostics are **implemented**. `backend/Dockerfile`, `frontend/Dockerfile`, and Compose hardening (Phase 7) remain **planned** and are explicitly labeled below.

---

## 1. Prerequisites

- **Target Host:** Linux VM or server (x86_64/arm64) with Docker Engine (`>= 24`) and Docker Compose plugin (`docker compose`), **or** local Python `3.12+` and Node.js `20/22+` for non-Docker development.
- **WooCommerce Store:**
  - Publicly reachable canonical **HTTPS** URL (e.g., `https://shop.example.com`) — **no HTTP->HTTPS or apex->`www.` redirects** on the configured base URL (`follow_redirects=False`, Decision E).
  - WooCommerce REST API v3 enabled (`/wp-json/wc/v3/`) with **Read-only** API Consumer Key (`ck_...`) and Consumer Secret (`cs_...`) generated in WooCommerce -> Settings -> Advanced -> REST API.
- **Reverse Proxy / TLS Terminator:** Caddy, Nginx, or Traefik on the host terminating HTTPS for your domain.

---

## 2. Installation (Source Checkout)

```bash
git clone <your-merchantop-repo-url> merchantop
cd merchantop
```

### Local Development Baseline (Currently Implemented)
- **Backend:**
  ```bash
  cd backend
  python -m venv .venv
  # Windows: .\.venv\Scripts\activate
  source .venv/bin/activate
  pip install -e ".[dev]"
  uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
  ```
- **Frontend:**
  ```bash
  cd frontend
  npm install
  npm run dev
  ```
  *(Note: In the Phase 0/1 baseline, check `frontend/.env` to ensure `BACKEND_URL=http://127.0.0.1:8000`, as a stale `8010` value was found in Phase 0.)*

---

## 3. Environment Variables & Secure Credential Configuration

Copy `.env.example` to `.env` (never commit `.env` to Git; verify `.gitignore` excludes `.env*` except `!.env.example`):

### Backend Environment Variables
| Variable | Status | Required | Purpose & Rules |
| :--- | :---: | :---: | :--- |
| `WOOCOMMERCE_STORE_URL` | Current | Yes | Canonical store base URL (`https://...`; `http://localhost` / `http://127.0.0.1` / `http://[::1]` allowed strictly for local dev). Must not return `3xx` redirects. |
| `WOOCOMMERCE_CONSUMER_KEY` | Current | Yes | WooCommerce REST API Read-only key (`ck_...`). Server-side only. |
| `WOOCOMMERCE_CONSUMER_SECRET` | Current | Yes | WooCommerce REST API Read-only secret (`cs_...`). Server-side only. |
| `WOOCOMMERCE_TIMEOUT_SECONDS` | Current | No (`10`) | Per-attempt read timeout in seconds. |
| `WOOCOMMERCE_MAX_RETRIES` | Current (Phase 2B) | No (`3`) | Max transient `GET` retry attempts (`0..5`). |
| `MERCHANTOP_RATE_LIMIT_REQUESTS` | Current | No (`100`) | Requests allowed per window per client IP. |
| `MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS` | Current | No (`60`) | Sliding window length in seconds. |
| `MERCHANTOP_MCP_API_KEY` *(+ `_SECONDARY`)* | Current (Phase 2A) | Yes (always) | High-entropy Bearer token(s) for `/mcp*` clients (`_SECONDARY` supports zero-downtime rotation; fail-closed even locally). |
| `MERCHANTOP_INTERNAL_API_KEY` | Current (Phase 2A) | Yes (always) | Shared server-to-server token for Next.js -> FastAPI `/api/*` (fail-closed even locally). |
| `MERCHANTOP_MCP_ALLOWED_HOSTS` | Current (Phase 3) | Yes (prod) | Comma-separated Host header allowlist for `TransportSecuritySettings` (local dev default `127.0.0.1:*,localhost:*,[::1]:*`; wildcards `*`/`*:*`/`*.domain` rejected). |
| `MERCHANTOP_MCP_ALLOWED_ORIGINS` | Current (Phase 3) | Yes (prod) | Comma-separated allowed `Origin` headers for browser/cross-origin MCP access (local dev default `http://127.0.0.1:*,http://localhost:*,http://[::1]:*`; empty `""` blocks all cross-origin headers; wildcards rejected). |
| `MERCHANTOP_TRUSTED_PROXIES` | Current (Phase 2A) | No (`""`) | Comma-separated proxy IPs/CIDRs (e.g., `127.0.0.1/32,172.18.0.0/16`) trusted for right-to-left `X-Forwarded-For` rate-limit resolution; empty ignores `X-Forwarded-For`. |

### Frontend Server-Only Environment Variables
*(Never prefix any secret with `NEXT_PUBLIC_`.)*

| Variable | Status | Required | Purpose & Rules |
| :--- | :---: | :---: | :--- |
| `BACKEND_URL` | Current | Yes | `http://127.0.0.1:8000` locally, or `http://backend:8000` in Docker Compose. |
| `MERCHANTOP_INTERNAL_API_KEY` | Current (Phase 2A) | Yes (always) | Must match backend `MERCHANTOP_INTERNAL_API_KEY`. |
| `MERCHANTOP_ADMIN_PASSWORD_HASH` | Current (Phase 4) | Yes (built-in auth) | Versioned `v1$scrypt` hash for `/login` (`cd frontend && node scripts/hash-password.mjs`). |
| `MERCHANTOP_SESSION_SECRET` *(+ `_SECONDARY`)* | Current (Phase 4) | Yes (built-in auth) | >=32-byte random secret for HMAC-SHA256 signing of HTTP-only session cookies (`_SECONDARY` optional for rotation). |
| `MERCHANTOP_SESSION_TTL_SECONDS` | Current (Phase 4) | No (`28800`) | Session lifetime in seconds (8 hours default). |
| `MERCHANTOP_COOKIE_SECURE` | Current (Phase 4) | No (`true` in prod) | Set `false` only for non-TLS `http://localhost` development. |
| `MERCHANTOP_TRUST_PROXY_HEADERS` / `MERCHANTOP_TRUSTED_PROXIES` / `MERCHANTOP_PUBLIC_ORIGIN` | Current (Phase 4A) | No (`false` / `""` / `""`) | If `MERCHANTOP_TRUST_PROXY_HEADERS=true`, both valid `MERCHANTOP_PUBLIC_ORIGIN` and non-empty `MERCHANTOP_TRUSTED_PROXIES` CIDRs are required (fail-closed otherwise); `X-Forwarded-Host`/`X-Forwarded-Proto` never override CSRF origin. |

### Secret Generation & Optional Secret Files (`*_FILE`)
- Generate high-entropy secrets (`openssl rand -hex 32`) for `MERCHANTOP_MCP_API_KEY`, `MERCHANTOP_INTERNAL_API_KEY`, and `MERCHANTOP_SESSION_SECRET`.
- **Current (Phase 2B):** Backend supports `WOOCOMMERCE_CONSUMER_KEY_FILE`, `WOOCOMMERCE_CONSUMER_SECRET_FILE`, `MERCHANTOP_MCP_API_KEY_FILE`, `MERCHANTOP_MCP_API_KEY_SECONDARY_FILE`, and `MERCHANTOP_INTERNAL_API_KEY_FILE`. Direct environment variables always take precedence over `*_FILE`; missing/unreadable secret files report `503` on `/ready` without exposing filesystem paths. (**[Target Phase 7]** mounts `/run/secrets/*` in Docker Compose.)

---

## 4. Docker Compose Deployment (**[Target Phase 7]**)

> **Current Baseline Note:** `docker-compose.yml` currently lacks `backend/Dockerfile`, `frontend/Dockerfile`, `BACKEND_URL=http://backend:8000`, `MERCHANTOP_*` secret forwarding, and lowercase `name: merchantop`. Docker Compose build/run becomes operational once Phase 7 tasks (`OPS-01`..`OPS-03`) land.

Target workflow after Phase 7:
```bash
# 1. Validate compose configuration
docker compose config

# 2. Build multi-stage non-root images and start stack
docker compose up -d --build

# 3. Inspect container health
docker compose ps
```
Key Compose topology invariants (`ADR-009`):
- `backend` runs Uvicorn with `--workers 1` (required for in-memory rate limiting), non-root user, and does **not** receive `MERCHANTOP_SESSION_SECRET`.
- `frontend` runs Next.js standalone server on `merchantop-net`, reaches backend at `http://backend:8000`, and receives **zero** `WOOCOMMERCE_*` variables.
- Bind ports to `127.0.0.1` (`127.0.0.1:8000:8000`, `127.0.0.1:3000:3000`) when placing Caddy/Nginx on the same host, or keep `backend:8000` internal to the reverse-proxy Docker network.

---

## 5. Health & Readiness Verification

1. **Liveness Probe (`GET /health`):**
   ```bash
   curl -i http://127.0.0.1:8000/health
   # Expected: HTTP 200 {"status":"ok"}
   ```
   Currently implemented; succeeds even before store credentials are set.

2. **Readiness Probe (`GET /ready` — Current Phase 2B):**
   ```bash
   curl -i http://127.0.0.1:8000/ready
   # Configured: HTTP 200 {"status":"ready","reason":null}
   # Unconfigured: HTTP 503 {"status":"not_ready","reason":"..."}
   ```
   Checks configuration validity locally without polling WooCommerce externally.

---

## 6. MCP Endpoint & Authentication Setup

- **Canonical Endpoint (`ADR-004` — Current Phase 3):** `https://<your-domain>/mcp` (`POST`, `GET`, `DELETE` Streamable HTTP; `/mcp/mcp` has been removed and returns `404`).
- **Target Client Headers (`ADR-002`):**
  ```text
  Authorization: Bearer <MERCHANTOP_MCP_API_KEY>
  ```
- **Verification with Official Python MCP SDK:**
  Connect `mcp.client.streamable_http.streamable_http_client("https://<your-domain>/mcp", ...)` -> `session.initialize()` -> `session.list_tools()` -> confirm exact 5 tools (`list_orders`, `get_order`, `search_products`, `get_product`, `low_stock_products`).

---

## 7. Dashboard Access & Authentication Options (Current Phase 4)

### Option 1 (Default): Built-In Signed HTTP-Only Cookie Auth
1. Generate a password hash via `cd frontend && node scripts/hash-password.mjs` and set `MERCHANTOP_ADMIN_PASSWORD_HASH` + a >=32-byte `MERCHANTOP_SESSION_SECRET` in `frontend/.env`.
2. Navigate to `https://<your-domain>/` -> unauthenticated requests redirect to `/login`.
3. Submit password -> `POST /api/auth/login` verifies `v1$scrypt` server-side (rate-limited after 5 failed attempts) and sets signed `HttpOnly`, `Secure` (prod), `SameSite=Lax` cookie `merchantop_session`.
4. Use **Sign out** (`POST /api/auth/logout`) to clear the browser cookie. *(Note: Stateless cookies cannot be invalidated server-side before `exp` if copied externally; rotate `MERCHANTOP_SESSION_SECRET` to invalidate all active sessions immediately.)*

### Option 2 (Alternative): Reverse-Proxy Basic / SSO Auth
If deploying behind an identity-aware proxy (e.g., Cloudflare Access, Authelia, Nginx `auth_basic`, or Tailscale):
- Terminate TLS + enforce SSO/Basic Auth at the proxy for `/` while leaving built-in session auth enabled for defense-in-depth, and set `MERCHANTOP_TRUST_PROXY_HEADERS=true`, `MERCHANTOP_TRUSTED_PROXIES=<proxy-ip-or-cidr>`, and `MERCHANTOP_PUBLIC_ORIGIN=https://<your-domain>` without exposing `/api/*` directly to browsers. Note: standard Next.js App Router `NextRequest` cannot inspect the raw TCP peer socket, so edge-proxy rate limiting is also recommended.

---

## 8. Reverse Proxy & HTTPS Example (Caddy)

```caddyfile
merchantop.example.com {
    # MCP endpoint -> Backend container
    handle /mcp* {
        reverse_proxy 127.0.0.1:8000
    }

    # Optional health probe (keep /api/* unexposed externally!)
    handle /health {
        reverse_proxy 127.0.0.1:8000
    }

    # Dashboard UI -> Frontend container
    handle {
        reverse_proxy 127.0.0.1:3000
    }
}
```
Notice `/api/*` is **never** routed directly to public browsers by the reverse proxy—only the Next.js server container calls `http://backend:8000/api/*` over the private Docker network.

---

## 9. Upgrade & Key Rotation Procedure

- **Rotating MCP / Session Keys (Zero-Downtime):**
  1. Set `MERCHANTOP_MCP_API_KEY` to the new key and move the old key to `MERCHANTOP_MCP_API_KEY_SECONDARY` (or set `MERCHANTOP_SESSION_SECRET` to the new secret and move the old secret to `MERCHANTOP_SESSION_SECRET_SECONDARY`).
  2. Reload/recreate containers (`docker compose up -d`).
  3. Update Agent Studio / MCP clients to the new Bearer token.
  4. Clear `MERCHANTOP_MCP_API_KEY_SECONDARY` / `MERCHANTOP_SESSION_SECRET_SECONDARY` and reload containers to revoke immediately.
- **Upgrading Releases:** Pull tagged release -> inspect `.env.example` diff -> `docker compose build` -> `docker compose up -d` -> verify `/health`, `/ready`, and `/mcp` `tools/list`.

---

## 10. Troubleshooting

| Symptom | Likely Cause | Resolution |
| :--- | :--- | :--- |
| `503 CONFIGURATION_ERROR` on `/ready` or UI | Missing `WOOCOMMERCE_*` env vars, non-HTTPS prod URL, or `3xx` redirect from store URL | Set canonical `https://` `WOOCOMMERCE_STORE_URL` directly (check `curl -I <store_url>/wp-json/wc/v3/orders`) and verify `.env` loaded |
| `502 UPSTREAM_AUTH_FAILED` / `UPSTREAM_ACCESS_DENIED` | WooCommerce returned `401`/`403` (wrong/revoked `ck_`/`cs_`, insufficient WooCommerce read permissions, or WAF blocking `MerchantOp-MCP-Connector/1.0`) | Regenerate Read-only REST key in WooCommerce and check WordPress security plugins/WAF |
| `421 Misdirected Request` on `/mcp` | `Host` header not in `MERCHANTOP_MCP_ALLOWED_HOSTS` | Add exact public hostname (`merchantop.example.com`) to `MERCHANTOP_MCP_ALLOWED_HOSTS` |
| `401 UNAUTHORIZED` on `/mcp` | Missing/invalid `Authorization: Bearer` header | Verify client token matches `MERCHANTOP_MCP_API_KEY` |
| `404 Not Found` on `/mcp/mcp` | Legacy double-mount URL used | Connect to canonical `/mcp` endpoint (`ADR-004`, Phase 3) |

---

## 11. Security Recommendations

1. Always generate **Read-only** WooCommerce REST API keys in WordPress (`Permissions: Read`), giving defense in depth alongside MerchantOp's `GET`-only client.
2. Never expose `/api/*` through your public reverse proxy.
3. Never run `--workers > 1` on Uvicorn until distributed rate limiting is implemented.
4. Keep `.env` permissions restricted (`chmod 600 .env`) and back up configuration outside Git.
