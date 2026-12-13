# ADR-008: Frontend Architecture — Auth, Contracts, XSS Prevention & Diagnostics

## 1. Status
Accepted & Implemented (Phase 4: `frontend/src/proxy.ts`, `frontend/src/lib/{auth,auth-password,session,csrf,login-rate-limit,validation,api}.ts`, `frontend/src/app/`, `frontend/src/components/`, `frontend/src/__tests__/`)

## 2. Context
Phase 0 audit identified multiple frontend issues across `frontend/src/`:
1. **No UI Authentication:** All dashboard pages (`/`, `/orders`, `/products`, etc.) are publicly accessible without login.
2. **Contract Drift & Broken Rendering:** `orders/[id]/page.tsx:55,83` renders non-existent `order.shipping_total` (`undefined USD`) and `item.id`; `products/[id]/page.tsx:83` uses `dangerouslySetInnerHTML={{ __html: product.description || ... }}` (an XSS sink on a non-existent field); `eslint.config.mjs:10` disables `@typescript-eslint/no-explicit-any`.
3. **Raw Error & URL Edge Cases:** `src/lib/api.ts:14-19` exposes raw `res.text()` / `err.message` in `res.details` (rendered directly in UI banners); `getOrder`/`getProduct` interpolate unvalidated `id`; `parseInt` produces `NaN`; `products/page.tsx` omits `encodeURIComponent(query)` on pagination links; `new Date(null)` renders `1/1/1970`.
4. **Runtime & Responsive Issues:** `frontend/.env` is pinned to stale port `8010`; `layout.tsx` nav bar lacks mobile responsiveness (overflows on narrow viewports); Dashboard (`/`) labels `/health` as `"MCP Server"` without checking `/ready`; `low-stock` and `mcp-tools` UIs display drifted bounds (`1..100`, `"strictly below"`, `search`).

## 3. Problem
How should the Next.js App Router frontend be architected to provide secure dashboard authentication, strict TypeScript contract fidelity, XSS/secret safety, responsive UX, and clear connection diagnostics?

## 4. Options Considered

### Option A: Client-Side SPA Calling Backend Directly
- **Rejected:** Exposes `MERCHANTOP_INTERNAL_API_KEY` or backend topology to the browser and weakens server-side isolation.

### Option B: Next.js Server-Side BFF + Built-In Signed HTTP-Only Cookie Auth
- Keep all FastAPI `/api/*` communication strictly inside Next.js Server Components/Route Handlers (`src/lib/api.ts`), enforce built-in signed HTTP-only session cookie authentication (with reverse-proxy Basic/SSO documented as an alternative), and enforce strict TypeScript domain types.

## 5. Decision
Adopt **Option B** (Phase 1B Decision B):

1. **Server / Client Boundary & Browser Secret Isolation:**
   - All fetches to FastAPI (`GET /api/*`, `/health`, `/ready`) execute strictly on the Next.js Node.js server via `src/lib/api.ts` using server-only `BACKEND_URL` and `MERCHANTOP_INTERNAL_API_KEY`.
   - Zero WooCommerce credentials, zero `MERCHANTOP_INTERNAL_API_KEY`, and zero `MERCHANTOP_SESSION_SECRET` ever enter `NEXT_PUBLIC_*`, Client Components, `localStorage`, `sessionStorage`, or serialized RSC payloads.
   - Browser never calls `/mcp` or WooCommerce directly.
2. **Built-In Dashboard Authentication:**
   - Protect all dashboard routes (`/`, `/orders*`, `/products*`, `/mcp-tools`, `/security`) via Next.js 16 `src/proxy.ts` plus independent server-side checks (`requirePageSession()`, Route Handlers, Server Actions, and `src/lib/api.ts`), redirecting unauthenticated page requests to `/login` and returning `401` JSON to API requests.
   - **`POST /api/auth/login` & `POST /api/auth/logout`:** Validate operator password against server-configured `MERCHANTOP_ADMIN_PASSWORD_HASH` (`v1$scrypt` via Node `crypto.scryptSync`, `timingSafeEqual`; generate with `node scripts/hash-password.mjs`) and issue an **HMAC-SHA256 signed HTTP-only session cookie** (`merchantop_session`):
     - `httpOnly: true` (inaccessible to JS)
     - `secure: true` in production (`NODE_ENV === "production"`, configurable override `MERCHANTOP_COOKIE_SECURE=false` strictly for local HTTP `localhost` testing)
     - `sameSite: "lax"`, `path: "/"`, bounded `maxAge`
     - Explicit `iat`/`exp`/`sid` claims (`MERCHANTOP_SESSION_TTL_SECONDS`, default `28800` = 8h)
     - Rotation support: verify signatures against `[MERCHANTOP_SESSION_SECRET, MERCHANTOP_SESSION_SECRET_SECONDARY]` while always signing new cookies with `MERCHANTOP_SESSION_SECRET`.
   - **CSRF & Login Rate Limiting:** Enforce `Origin`/`Host` same-origin validation on `POST /api/auth/login` and `POST /api/auth/logout` (never trusting `X-Forwarded-Host`/`X-Forwarded-Proto`; enabling `MERCHANTOP_TRUST_PROXY_HEADERS=true` fails closed unless valid `MERCHANTOP_PUBLIC_ORIGIN` and `MERCHANTOP_TRUSTED_PROXIES` are configured), plus an in-process sliding-window failed-login limiter (single-instance; ignores `X-Forwarded-For` unless an authenticated peer IP within `MERCHANTOP_TRUSTED_PROXIES` is provided).
   - **Alternative Option:** Operators running behind corporate SSO/reverse-proxy Basic Auth can document/enable proxy auth in `docs/deployment/self-hosted.md`, while built-in auth remains active by default.
3. **Strict TypeScript Contracts & Safe Rendering:**
   - Remove `@typescript-eslint/no-explicit-any: "off"` from `eslint.config.mjs` and define exact TS interfaces (`OrderSummary`, `Order`, `OrderLineItem`, `ProductSummary`, `Product`, `PaginatedResponse<T>`, `LowStockResponse`, `ApiError`) matching `ADR-005`.
   - Remove `order.shipping_total`, `item.id` (key by `${item.product_id}-${idx}`), and `product.description` / `dangerouslySetInnerHTML` completely. Render all fields via React text interpolation (auto-escaped).
   - Guard nullable `date_created` / `date_modified` (`"—"` when `null`).
4. **Input & Error Handling in `src/lib/api.ts`:**
   - Validate `id` as strictly numeric positive integer (`^[1-9]\d*$`) before calling `/api/orders/${id}` or `/api/products/${id}` (returning local 400/404 UI state if invalid).
   - Clamp `page` (`parseInt` fallback `1` if `NaN` or `< 1`) and `threshold` (`0..100`), and `encodeURIComponent(query)` in pagination `<Link>` hrefs.
   - Parse structured backend error JSON (`{code, message, request_id}`) and render **only** safe sanitized human-readable messages + `request_id` for support—never raw `res.text()` or `err.message`.
5. **UX, Responsive Navigation, & Connection Diagnostics:**
   - Replace overflowing horizontal `<nav>` with a responsive header (mobile drawer/wrap + desktop bar, plus Sign Out button) verified across desktop/tablet/mobile with zero horizontal overflow.
   - Update Dashboard (`/`) and `/security` to query `/health` (Backend API Liveness), `/ready` (Backend Config Readiness), `/api/orders?page=1&per_page=1` (WooCommerce Store Connectivity, distinguishing backend `401` internal auth failure from WooCommerce `502` upstream auth failure and `503` misconfiguration), and `POST /mcp` (MCP reachability/`auth_required` without inferring token config).
   - Update `/products/low-stock` to display truncation notices (`truncated`, `scanned_items`, `total_items`), use `min=0, max=100`, and match `"at or below"`. Update `/mcp-tools` to match `docs/api/mcp-contract.md` (`search`, `0..100`, `<=`).
   - Add `loading.tsx` skeletons and explicit empty/error states on routes.
   - Clean stale `frontend/.env` `8010` override (default `http://127.0.0.1:8000` locally, `http://backend:8000` in Docker).

## 6. Rationale
- Signed HTTP-only cookies provide stateless verification in Next.js without needing Redis or a session database (preserving `ADR-001`).
- Strict TypeScript interfaces + removing `dangerouslySetInnerHTML` eliminate an entire class of UI runtime bugs and XSS vulnerabilities.
- Clear distinction between `/health`, `/ready`, and upstream `502`/`503` makes self-hosted onboarding self-diagnosable.

## 7. Trade-offs
- Stateless signed cookies cannot be individually revoked server-side before `exp` unless `MERCHANTOP_SESSION_SECRET` is rotated (which immediately invalidates all sessions).
- Enabling `no-explicit-any` requires typing every page component prop and API response cleanly.

## 8. Security Implications
- Eliminates unauthenticated UI exposure, stored XSS via `dangerouslySetInnerHTML`, URL path traversal via `id`, and raw backend error leakage via `res.details`.
- Ensures `SameSite=Lax`, `HttpOnly`, `Secure`, and Origin checks defend against session theft and CSRF.

## 9. Consequences
- Phase 4 implements `/login`, `/logout`, session signing/verification utilities, strict TS models, sanitized `api.ts`, responsive nav, `loading.tsx`, and updated `/`, `/orders*`, `/products*`, `/mcp-tools`, `/security` views.

## 10. Acceptance Criteria
1. Unauthenticated requests to `/` or `/orders` redirect to `/login`; valid password sets signed `HttpOnly`, `SameSite=Lax` cookie (`Secure` in prod) and grants access; expired or tampered cookies fail closed.
2. `npm run lint` (with `no-explicit-any` enabled), `npx tsc --noEmit`, and `npm run build` pass with zero errors.
3. Zero occurrences of `dangerouslySetInnerHTML`, `NEXT_PUBLIC_` secrets, `localStorage` secrets, or raw `res.text()` rendering.
4. `Orders`, `OrderDetail`, `Products`, `ProductDetail`, `LowStock` (with truncation notice), `McpTools`, and `Security` render clean loading/empty/error states (including 502/503 diagnostics) and have zero horizontal overflow on mobile.
