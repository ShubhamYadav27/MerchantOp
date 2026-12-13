# ADR-003: Secret Management

## 1. Status
Accepted (Phase 2B Implemented: deterministic `backend/.env` loading, `*_FILE` secret support with OS env precedence, safe `/ready` `503` degradation, and server-side key isolation; Phase 4/7 Pending: dashboard session secret & Docker secret examples)

## 2. Context
MerchantOp handles sensitive credentials:
- `WOOCOMMERCE_CONSUMER_KEY` (`ck_...`) and `WOOCOMMERCE_CONSUMER_SECRET` (`cs_...`), which grant HTTP Basic Auth access to the merchant's store.
- `MERCHANTOP_MCP_API_KEY` and `MERCHANTOP_INTERNAL_API_KEY` (`ADR-002`).

Phase 0 audit identified that:
- `backend/app/config.py:16` loads `env_file=".env"` relative to the current working directory (so running from repo root ignores `backend/.env`), and `backend/.env` / root `.env` are absent by default.
- `frontend/.env:1` currently contains `BACKEND_URL=http://127.0.0.1:8010` (stale port, though `.gitignore` excludes it).

## 3. Problem
How should MerchantOp store, load, validate, rotate, and protect credentials across local development and self-hosted Docker deployments without introducing unnecessary vault/database infrastructure or risking frontend/log exposure?

## 4. Options Considered

### Option A: Server-Side Environment Configuration (`.env` + OS/Docker Secrets)
- Secrets are supplied exclusively to server-side containers/processes via environment variables or mounted Docker secret files (`*_FILE` or `.env` ignored by Git).
- Loaded into memory at startup via `pydantic-settings`.

### Option B: Database-Backed Encrypted Credential Vault with UI Onboarding
- Allow merchants to enter `ck_`/`cs_` keys in the Next.js UI and persist them encrypted in a database.
- **Deferred (Not selected for initial Stage A):** Requires a persistent database, master encryption key (KEK/DEK) management, key rotation/re-encryption workflows, authenticated admin RBAC, and backup/recovery runbooks.

## 5. Decision
Select **Option A: Server-Side Environment Configuration** for Stage A:
1. **Required Backend Secrets & Store Variables:**
   - `WOOCOMMERCE_STORE_URL` (HTTPS required; strict `localhost`/`127.0.0.1`/`::1` HTTP dev exception only)
   - `WOOCOMMERCE_CONSUMER_KEY`
   - `WOOCOMMERCE_CONSUMER_SECRET`
   - `MERCHANTOP_MCP_API_KEY` (or `MERCHANTOP_MCP_API_KEYS`)
   - `MERCHANTOP_INTERNAL_API_KEY`
2. **Required Frontend Server-Only Variables:**
   - `BACKEND_URL` (e.g., `http://127.0.0.1:8000` locally or `http://backend:8000` in Docker Compose)
   - `MERCHANTOP_INTERNAL_API_KEY` (matching backend)
   - `MERCHANTOP_DASHBOARD_PASSWORD_HASH` (or server-configured password setting) and `MERCHANTOP_SESSION_SECRET` (plus optional `MERCHANTOP_SESSION_SECRET_PREVIOUS` for zero-downtime cookie secret rotation, `MERCHANTOP_SESSION_TTL_SECONDS`, `MERCHANTOP_COOKIE_SECURE`) (`ADR-002`, `ADR-008`)
3. **Deterministic Loading:** `Settings` resolves `.env` deterministically relative to `backend/` (with OS environment variables always taking precedence, and optional Docker `*_FILE` path reading if mounted at `/run/secrets/*`).
4. **Startup & Safe Error Behavior:** Process boots cleanly even if WooCommerce store credentials are missing (enabling `/health` liveness), while `/ready` reports `503` with a non-secret reason (`"WooCommerce credentials are not configured."`) and tool/API calls return sanitized `ConfigurationError` (`503` / MCP `isError=True`).
5. **Strict Browser & Log Isolation:** Never store secrets in `NEXT_PUBLIC_*`, `localStorage`, `sessionStorage`, client components, or browser cookies (except signed/encrypted opaque HTTP-only session tokens for dashboard auth). Never print or log secret values, `Authorization` headers, or raw Basic Auth strings.

## 6. Rationale
- Keeps Stage A stateless and database-free while aligning cleanly with Docker Compose, Kubernetes Secrets, systemd `EnvironmentFile`, and Fly/Railway/Render env injection.
- Prevents accidental plaintext secret persistence on disk by the application itself.
- If UI-based credential onboarding (Phase 4 evolution) is ever promoted from read-only connection testing to persistent storage, it MUST NOT write plaintext `.env` files from a web route; it would trigger a formal prerequisite gate requiring encrypted DB persistence, KMS/master key management, strict admin authZ, and recovery procedures.

## 7. Trade-offs
- Updating WooCommerce keys or MerchantOp tokens requires updating the host `.env`/secret manager and restarting/reloading the container.
- UI onboarding in Phase 4 focuses on **connection status diagnostics, safe non-secret configuration inspection (e.g., masked status / store host health), and operator setup guidance** rather than persisting raw `ck_`/`cs_` secrets from the browser.

## 8. Security Implications
- **`.gitignore` Hygiene:** `.env` and `.env.*` (except `!.env.example`) remain strictly ignored; `.env.example` holds empty/placeholder values only.
- **No Plaintext Echo:** `WooCommerceClient` computes Basic Auth headers internally and never embeds credentials into URLs (`?consumer_key=...` query params are forbidden—Basic Auth header over HTTPS only), logs, or exceptions.
- **URL Validation Guardrail & Redirect Security:** `normalized_store_url` + `urlparse` prevents credentials from being sent over plain HTTP to non-loopback domains (`http://localhost.evil.com`). `follow_redirects=False` ensures Basic Auth credentials are never forwarded across unexpected 3xx redirects; redirects trigger a safe `ConfigurationError` (`ADR-006`).

## 9. Consequences
- `backend/app/config.py` must be updated in Phase 2 to resolve `.env` cleanly independent of CWD and declare the auth/host settings.
- `frontend/.env` stale `8010` override should be cleaned up when implementation resumes.
- Docker Compose must keep WooCommerce secrets strictly on the `backend` service (`environment:` / `env_file:`), never passed to `frontend`.

## 10. Acceptance Criteria
1. Automated secret scan confirms zero `ck_`, `cs_`, `NEXT_PUBLIC_` secret variables, or hardcoded tokens across source, tests, and docs.
2. Backend starts cleanly without WooCommerce `.env` configured: `/health` returns `200`, `/ready` returns `503`, and `/api/*` returns sanitized `503` without tracebacks or secret strings.
3. Logs emitted during auth failures, timeouts, and normal requests contain zero `Authorization` headers, consumer keys, or secrets.
4. `frontend` container environment contains zero `WOOCOMMERCE_*` variables.
