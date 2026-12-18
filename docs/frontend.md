# MerchantOp Frontend Architecture

## Purpose
The MerchantOp Frontend is a human-facing verification and onboarding UI built with Next.js 16 (App Router), React 19, TypeScript (`strict`, `noImplicitAny`), and Tailwind CSS.
It demonstrates and verifies the read-only operations exposed by the MerchantOp backend without connecting directly to `/mcp` or WooCommerce.

## Authentication & Security Model (Implemented Phase 4)

1. **No Direct MCP or WooCommerce Connection:** Browser clients never connect to `/mcp` or WooCommerce directly; all backend calls run server-side inside Next.js Server Components and Route Handlers using `BACKEND_URL` and server-only `MERCHANTOP_INTERNAL_API_KEY` (`X-Internal-API-Key`).
2. **Dashboard Session Authentication (`FE-01`):**
   - **Login / Logout Workflow:** Unauthenticated page requests redirect to `/login`; submitting the operator password posts same-origin JSON to `POST /api/auth/login`, and signing out posts same-origin to `POST /api/auth/logout`.
   - **Password Hashing:** `MERCHANTOP_ADMIN_PASSWORD_HASH` stores a versioned `v1$scrypt$16384$8$1$<saltHex>$<hashHex>` digest verified with Node.js `crypto.scryptSync` and `crypto.timingSafeEqual`. Generate locally via `cd frontend && node scripts/hash-password.mjs`.
   - **Signed Cookie Format & Lifecycle:** Cookie `merchantop_session` carries `v1.<base64url(payload)>.<base64url(hmacSha256)>` (`{ v: 1, iat, exp, sid }`), signed with `MERCHANTOP_SESSION_SECRET` (`>= 32` chars). Cookie attributes: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` (default `28800`s / 8 hours), `Secure` in production (`NODE_ENV === "production"`, overridable via `MERCHANTOP_COOKIE_SECURE=false` strictly for local HTTP dev). Logout clears the cookie with matching attributes.
   - **Secret Rotation & Hash Changes:** New cookies always sign with `MERCHANTOP_SESSION_SECRET`; verification accepts both `MERCHANTOP_SESSION_SECRET` and optional `MERCHANTOP_SESSION_SECRET_SECONDARY`. Changing `MERCHANTOP_ADMIN_PASSWORD_HASH` prevents future logins immediately, while previously issued stateless cookies remain valid until `exp` unless `MERCHANTOP_SESSION_SECRET` (and `_SECONDARY`) are rotated.
   - **Stateless Cookie Limitation:** Because sessions are stateless signed cookies (no DB/Redis in Stage A), clearing the browser cookie on logout does not revoke an already-copied cookie before `exp` unless signing secrets rotate.
   - **Route & Data-Access Protection:** `src/proxy.ts` enforces session redirects (`/login`) on UI routes and `401` on protected `/api/*`; independently, `requirePageSession()`, `GET /api/diagnostics`, Server Actions, and `src/lib/api.ts` verify `getCurrentSession()` server-side before fetching backend data.
   - **CSRF Protection & Login Rate Limiting:** `POST /api/auth/login` and `POST /api/auth/logout` require a valid same-origin `Origin` matching the validated `Host` or explicit canonical `MERCHANTOP_PUBLIC_ORIGIN`. Arbitrary `X-Forwarded-Host`/`X-Forwarded-Proto` headers are **never** trusted for CSRF; setting `MERCHANTOP_TRUST_PROXY_HEADERS=true` fails closed unless both valid `MERCHANTOP_PUBLIC_ORIGIN` and `MERCHANTOP_TRUSTED_PROXIES` CIDRs are configured. Repeated failed logins are bounded by an in-process sliding-window limiter (`5` failures / `15` min); because Next.js App Router `NextRequest` cannot authenticate raw TCP peer sockets, `X-Forwarded-For` is ignored unless an authenticated peer IP inside `MERCHANTOP_TRUSTED_PROXIES` is present (single-instance limiter; shared reverse-proxy throttling recommended in multi-instance setups).
3. **XSS Removal, Strict Types & Input Validation (`FE-02`, `FE-03`):**
   - `@typescript-eslint/no-explicit-any: "error"` and `noImplicitAny: true` are active; zero `any` types remain in `frontend/src/`.
   - `dangerouslySetInnerHTML`, `product.description`, `order.shipping_total`, and `item.id` were removed.
   - Route IDs (`/orders/[id]`, `/products/[id]`) enforce positive 32-bit decimal integers before backend calls; pagination (`page >= 1`), query encoding (`URLSearchParams`), and `low-stock` thresholds (`0..100` inclusive, default `5`) are strictly validated/clamped.
   - Error banners show sanitized messages and backend `request_id` without raw `res.text()`, credentials, or stack traces.
4. **Server-Side Connection Diagnostics (`ONB-01`):**
   - Dashboard (`/`) and Security (`/security`) display `getDiagnostics()` checks for Backend Liveness (`/health`), Readiness (`/ready` — explicitly labeled as local config validation, not live WooCommerce reachability), WooCommerce Read-Only API (`/api/orders?page=1&per_page=1` — distinguishing `401` internal `backend_auth_failed` from `502` WooCommerce `auth_failed`), and MCP Streamable HTTP (`/mcp` — reports `"Authentication Required"` when HTTP `401` is returned without inferring backend token configuration state).

## Available Routes & UX (`FE-04`)
- `/login` — unauthenticated sign-in form.
- `/` — authenticated overview, Connection Diagnostics, and recent orders snapshot.
- `/orders` & `/orders/[id]` — paginated normalized orders and line items.
- `/products` & `/products/[id]` — searchable normalized product catalog.
- `/products/low-stock` — inclusive (`<=`) low-stock view with 5-page / 250-item scan/truncation banners.
- `/mcp-tools` — directory of the 5 approved read-only MCP tools.
- `/security` — architecture enforcement panel and diagnostics.
- Responsive navigation (`Navbar.tsx`) with desktop links, mobile drawer toggle, active route indicator, and Sign Out button; `loading.tsx` skeletons across all dashboard routes.

## Testing & Verification (`FE-04`)
```bash
cd frontend
npm run lint
npx tsc --noEmit
npm test          # runs Vitest + React Testing Library
npm run build
```

## Remaining Roadmap Work
- **Phase 5A (Complete):** Offline live-test isolation and staging setup guide.
- **Phase 5B (Planned / Not Started):** Authorized live WooCommerce staging integration & security gate.
- **Phase 6 (Not Started):** Agent Skill packaging.
- **Phase 7 (Not Started):** Production Dockerfiles, Compose hardening, and CI pipeline.
*(Note: Passing automated Vitest/lint/build checks does not certify live WooCommerce connectivity or production readiness without live deployment and store credentials.)*
