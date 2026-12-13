# ADR-009: Deployment, Containerization, and Operations

## 1. Status
Accepted (Phase 2B Partially Implemented: `GET /ready` and `*_FILE` secret loading in `backend/app/main.py` & `backend/app/config.py`; Phase 7 Pending: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` hardening)

## 2. Context
Phase 0 verified that [docker-compose.yml](file:///c:/MerchantOp/docker-compose.yml) references `build: context: ./backend` and `build: context: ./frontend`, yet:
1. **Zero Dockerfiles exist** in `backend/` or `frontend/`.
2. `docker-compose.yml` uses `name: MerchantOp` (uppercase—Docker Compose project names should be lowercase `merchantop`), omits `BACKEND_URL=http://backend:8000` on `frontend`, omits `MERCHANTOP_*` auth/rate-limit/timeout/allowed-host variables, lacks container healthchecks, and lacks resource/restart/non-root hardening.
3. No `/ready` endpoint exists on the backend to distinguish process liveness (`/health`) from store configuration readiness.

## 3. Problem
How should MerchantOp be packaged and operated as a reproducible, secure, self-hosted single-merchant Docker deployment (`ADR-001`) without exposing internal backend ports unnecessarily or introducing unverified persistent infrastructure?

## 4. Options Considered

### Option A: Single-Container Combined Node+Python Image
- **Rejected:** Mixes toolchains, complicates non-root isolation, prevents independent scaling/restarts, and violates clear separation between frontend and backend secrets (`ADR-003`).

### Option B: Two-Container Docker Compose Stack (`backend` + `frontend`) Behind Reverse Proxy TLS
- Multi-stage non-root `backend/Dockerfile` (`python:3.12-slim`) and `frontend/Dockerfile` (`node:22-alpine` / LTS with Next.js standalone output), connected on a private Docker network, fronted by an operator-managed TLS reverse proxy (Caddy/Nginx/Traefik).

## 5. Decision
Adopt **Option B**:

1. **Backend Dockerfile (`backend/Dockerfile`):**
   - **Multi-stage build:** Builder stage installs `pip install --no-cache-dir .` (without `[dev]` tooling in production runtime); runtime stage copies installed site-packages and `app/` into a clean `python:3.12-slim` image.
   - **Non-root execution:** Create dedicated `merchantop` UID/GID (e.g. `10001`), `USER merchantop`.
   - **Runtime Command:** `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1` (`--workers 1` required while rate limiter is process-local per `ADR-001` / `PRD.md`).
   - **Graceful Shutdown:** Handles `SIGTERM` natively via Uvicorn so FastAPI `lifespan` closes `StreamableHTTPSessionManager` and `app.state.wc_http_client`.
   - **Container `HEALTHCHECK`:** Probes `http://127.0.0.1:8000/health` (unauthenticated liveness).
2. **Frontend Dockerfile (`frontend/Dockerfile`):**
   - **Multi-stage build:** Dependency install -> `next build` (`output: "standalone"` in `next.config.ts`) -> minimal `node:22-alpine` runtime stage copying `.next/standalone`, `.next/static`, and `public`.
   - **Non-root execution:** Uses non-root `nextjs` UID/GID (`10001`).
   - **Container `HEALTHCHECK`:** Probes `/` or `/login` (returns `200`/`307`).
3. **Docker Compose & Internal Networking (`docker-compose.yml`):**
   - Lowercase project name (`name: merchantop`).
   - Private bridge network (`merchantop-net`):
     - `frontend` reaches `backend` via `BACKEND_URL=http://backend:8000` inside `merchantop-net`.
     - **Port Exposure Policy:** Do **not** expose `backend:8000` publicly to `0.0.0.0` in production unless fronted by TLS reverse proxy; bind loopback (`127.0.0.1:8000:8000`, `127.0.0.1:3000:3000`) by default or route exclusively through reverse proxy on `merchantop-net` (`frontend` -> `/` and `backend` -> `/mcp`, `/health`, `/ready`).
   - **Secret Isolation:** Only `backend` receives `WOOCOMMERCE_*` and `MERCHANTOP_MCP_API_KEY`; `frontend` receives `BACKEND_URL`, `MERCHANTOP_INTERNAL_API_KEY`, `MERCHANTOP_DASHBOARD_PASSWORD_HASH`, and `MERCHANTOP_SESSION_SECRET`; `MERCHANTOP_INTERNAL_API_KEY` is shared between `backend` and `frontend`.
   - **Optional Docker Secrets:** Support `*_FILE` environment variable fallback (e.g., `/run/secrets/woocommerce_consumer_secret`) in `Settings` for Swarm/Compose `secrets:` deployments.
   - **Resource Limits & Restart Policy:** Explicit `deploy.resources.limits` / `mem_limit` & `cpus` guidance and `restart: unless-stopped`.
4. **Health (`/health`) vs Readiness (`/ready`):**
   - `GET /health`: Unauthenticated, zero external I/O, returns `200 {"status": "ok"}` whenever FastAPI event loop is alive.
   - `GET /ready`: Unauthenticated (returns zero secrets/merchant data), validates `Settings` completeness and URL/HTTPS constraints (`normalized_store_url`, `urlparse`, credentials present, internal/MCP auth keys configured). Returns `200 {"status": "ready"}` or `503 {"status": "not_ready", "reason": "<safe non-secret summary>"}`. Never hits WooCommerce over the network on every orchestrator poll (prevents healthcheck-induced upstream rate limits!).
5. **Reverse Proxy & TLS Termination:**
   - Self-hosted production deployments MUST terminate HTTPS at a reverse proxy (Caddy, Nginx, or Traefik) in front of `/mcp` and `/`, forwarding `Host` and `X-Request-ID`, with `MERCHANTOP_ALLOWED_HOSTS` set to the public domain (`ADR-004`).
   - Optionally, operators may enable reverse-proxy Basic/SSO authentication in front of the frontend UI in addition to or as a documented alternative to built-in session auth (`ADR-002`).
6. **Persistent Data Requirements:**
   - **None in Stage A:** Both containers are stateless. No volumes are required in production (local dev hot-reload bind mounts belong in `docker-compose.override.yml`, not production `docker-compose.yml`).

## 6. Rationale
- Multi-stage standalone builds keep images small, fast, and free of dev compilers/test tools.
- Keeping `/ready` local (config validation only) prevents Kubernetes/Docker readiness probes from hammering WooCommerce every 10 seconds.
- Binding loopback or keeping `backend` internal prevents unencrypted HTTP exposure of Bearer tokens or `/api/*`.

## 7. Trade-offs
- Local dev hot-reload bind mounts (`./backend:/app`) must live in an override file or dev target rather than production `docker-compose.yml` so production runs immutable built images.
- Single-worker `--workers 1` caps backend concurrency at one Python asyncio process (sufficient for Stage A single-store read traffic; multi-worker requires external rate-limit store later).

## 8. Security Implications
- Non-root UIDs limit blast radius on container compromise.
- `frontend` container has zero WooCommerce credentials even if compromised.
- TLS reverse proxy protects `Authorization: Bearer` tokens and dashboard session cookies (`Secure=true`) in transit.

## 9. Consequences
- Phase 7 creates `backend/Dockerfile`, `frontend/Dockerfile`, updates `next.config.ts` (`output: "standalone"`), updates `docker-compose.yml`, and verifies `docker compose config` + `docker compose up --build`.
- Phase 2 implements `GET /ready` and optional `*_FILE` secret loading.

## 10. Acceptance Criteria
1. `docker compose config` validates cleanly with zero errors.
2. `docker compose up --build` starts both `backend` and `frontend` as non-root users (`id` != `0`) and passes container healthchecks.
3. `frontend` reaches `backend` via `http://backend:8000` on `merchantop-net` while `frontend` env contains zero `WOOCOMMERCE_*` variables.
4. Sending `SIGTERM` closes the HTTPX pool and MCP session manager cleanly with exit code `0`.
5. `GET /health` returns `200` even without `.env`; `GET /ready` returns `503` without store config and `200` when configured.
