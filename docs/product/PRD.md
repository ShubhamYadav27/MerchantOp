# Product Requirements Document (PRD) — MerchantOp

**Document Status:** Approved Design Baseline (Phase 1A)  
**Product Name:** MerchantOp  
**Deployment Target (Stage A):** Self-Hosted, Single-Merchant per Deployment  
**Primary Integration:** WooCommerce REST API v3  

---

## 1. Product Vision

MerchantOp is a secure merchant-operations integration platform that enables AI agents and developers to access merchant commerce data through controlled interfaces, standardized tools, and reusable workflows.

For its initial production release (Stage A), MerchantOp provides a hardened, self-hosted, single-merchant connector for **WooCommerce**. Each merchant deploys an independent instance connected to one store, exposing read-only commerce capabilities through:
1. An authenticated **Model Context Protocol (MCP)** server over **Streamable HTTP** (`/mcp`).
2. A protected **FastAPI backend API** (`/api/*`) powering a **Next.js verification and operations dashboard**.
3. Clear operational health/readiness endpoints and containerized deployment.

---

## 2. Problem Statement

Merchants and AI-agent developers who want AI assistants (such as Agent Studio) to inspect store orders, catalog items, and low-stock risks face four recurring problems when connecting directly to WooCommerce REST APIs:
1. **Over-privileged Credentials:** WooCommerce REST keys often have broad read/write scope, and giving agents direct HTTP/URL access risks destructive mutations (`POST`/`PUT`/`DELETE`) or arbitrary WordPress endpoint probing.
2. **PII Overexposure:** Raw WooCommerce order payloads include customer emails, phone numbers, billing addresses, shipping addresses, and payment/gateway metadata that agents do not need for operational lookups.
3. **Unbounded & Fragile Queries:** Direct API usage lacks consistent pagination caps, input bounds, retry/backoff rules, and sanitized error messages, risking upstream 429 rate-limit lockouts or leakage of Basic Auth headers/URLs in error tracebacks.
4. **Protocol & Verification Gap:** WooCommerce does not natively expose an MCP Streamable HTTP interface, nor a read-only verification UI to confirm store connectivity without handing raw API keys to browser code.

MerchantOp solves this by interposing a deterministic, typed, read-only gateway between AI agents/operators and the merchant's WooCommerce store.

---

## 3. Target Users & Personas

| Persona | Role | Primary Goals | Key Constraints |
| :--- | :--- | :--- | :--- |
| **Merchant Operator** | Store owner or operations manager | Monitor recent orders, verify catalog stock, identify low-stock SKUs, confirm WooCommerce connectivity safely | Must not accidentally mutate store state; must not expose WooCommerce keys in the browser |
| **AI / Agent Developer** | Engineer integrating Agent Studio or custom MCP clients | Discover deterministic MCP tools over Streamable HTTP, invoke read-only order/product queries, receive typed schemas and predictable errors | Needs exact `/mcp` routing, clear auth headers, strict parameter schemas, and protocol-compliant `isError` handling |
| **Self-Hosted Platform / DevOps Admin** | Engineer deploying MerchantOp via Docker / VM | Deploy one isolated instance per store, manage secrets via server-side environment variables, verify `/health` & `/ready`, monitor logs without secret leaks | Needs reproducible Dockerfiles, non-root containers, host-header allowlisting behind reverse proxies, and no unnecessary DB/Redis dependencies |

---

## 4. Core Merchant Workflows

1. **Deployment & Store Connection Verification**
   - Operator or DevOps admin configures WooCommerce store URL, consumer key, consumer secret, and MerchantOp access tokens in server-side environment configuration.
   - Deployment starts backend and frontend services; `/health` confirms process liveness and `/ready` confirms configuration readiness.
   - Operator opens the MerchantOp dashboard to verify store connectivity, review the 5 exposed MCP tools, and inspect security posture without exposing secrets to browser JavaScript.
2. **Agent-Driven Order Triage (via MCP)**
   - AI agent connects to `POST /mcp` with Bearer authentication, initializes a Streamable HTTP session, and discovers the 5 approved tools.
   - Agent calls `list_orders` (with optional status/search/pagination) or `get_order(order_id)` to answer operator questions about order status, totals, and line items, without receiving customer contact PII.
3. **Agent-Driven Catalog & Low-Stock Intelligence (via MCP)**
   - AI agent calls `search_products` or `get_product(product_id)` to check price and stock status.
   - Agent calls `low_stock_products(threshold)` to identify managed-inventory items whose stock quantity is at or below the threshold.
4. **Human Verification & Manual Inspection (via Dashboard)**
   - Merchant operator uses the Next.js UI (`/`, `/orders`, `/orders/[id]`, `/products`, `/products/[id]`, `/products/low-stock`, `/mcp-tools`, `/security`) to inspect the exact same normalized data served to agents via controlled server-side `/api/*` calls.

---

## 5. Functional Requirements

| ID | Requirement | Mapped Component(s) |
| :--- | :--- | :--- |
| **FR-1** | Expose an MCP-compliant server over **Streamable HTTP** directly at `/mcp` (no `/mcp/mcp` double prefix, no legacy SSE or WebSockets). | FastAPI Root Mount + `MCPServer.streamable_http_app` (`ADR-004`) |
| **FR-2** | Expose **exactly five read-only MCP tools**: `list_orders`, `get_order`, `search_products`, `get_product`, `low_stock_products` (bounded multi-page scan up to 5 pages / 250 products with explicit truncation indicator), with `ToolAnnotations(readOnlyHint=True)`. | MCP Tool Registry & `ProductService` (`ADR-007`, `docs/api/mcp-contract.md`) |
| **FR-3** | Enforce strict authentication on `/mcp` (Bearer token), `/api/*` (`X-Internal-API-Key`), and the dashboard (built-in signed HTTP-only session cookie with expiry, rotation, `Secure`, `SameSite`, and CSRF checks, or optional reverse-proxy auth); leave `/health` and `/ready` unauthenticated. | Auth Middleware / Dependencies (`ADR-002`, `ADR-008`) |
| **FR-4** | Enforce `GET`-only outbound requests to allowlisted WooCommerce v3 REST paths (`/orders`, `/orders/{id}`, `/products`, `/products/{id}`), rejecting arbitrary URLs, `3xx` redirects (`follow_redirects=False` -> `ConfigurationError`), and non-HTTPS production URLs (strictly scoped `localhost`/`127.0.0.1`/`::1` dev exception). | `WooCommerceClient` (`ADR-006`) |
| **FR-5** | Normalize all order and product payloads through typed Pydantic models using `extra="ignore"` to strip customer PII (`billing`, `shipping`, `email`, `phone`) and raw upstream metadata. | Domain Models & `OrderService` / `ProductService` (`ADR-005`) |
| **FR-6** | Share a single domain service layer (`OrderService`, `ProductService`) between MCP tools and FastAPI `/api/*` endpoints so business rules (pagination, low-stock filtering, PII stripping) are never duplicated. | Service Layer (`ADR-005`) |
| **FR-7** | Provide bounded pagination (`page >= 1`, `1 <= per_page <= 50`) and populate `total_items` and `total_pages` from WooCommerce `X-WP-Total` / `X-WP-TotalPages` headers. | `WooCommerceClient`, Services, `PaginatedResponse` (`ADR-005`) |
| **FR-8** | Return deterministic, sanitized errors mapped across all domain exceptions (HTTP status + JSON error code/message for `/api/*`; `CallToolResult(isError=True)` for MCP tool execution errors). | Exception Handlers & `docs/api/error-taxonomy.md` |
| **FR-9** | Provide a responsive Next.js App Router verification UI (`/` and subpages) communicating exclusively via server-side Next.js fetches to controlled FastAPI `/api/*` routes, never calling `/mcp` or WooCommerce from the browser. | Next.js Frontend (`ADR-002`, `ADR-003`) |
| **FR-10** | Implement bounded transient retry with exponential backoff + jitter (respecting `Retry-After` on 429) using pooled `httpx.AsyncClient` lifecycle management. | `WooCommerceClient` & FastAPI Lifespan |
| **FR-11** | Provide `/health` (liveness) and `/ready` (configuration/readiness) endpoints and reproducible Docker Compose deployment with multi-stage non-root Dockerfiles. | FastAPI Main + Dockerfiles + `docker-compose.yml` |

---

## 6. Non-Functional Requirements

| Category | Requirement | Verification Approach |
| :--- | :--- | :--- |
| **Security** | Zero WooCommerce secrets in browser JS, `NEXT_PUBLIC_*`, `localStorage`, logs, error responses, or git-tracked files. | Static scan + unit/integration tests + `threat-model.md` |
| **Protocol Fidelity** | MCP endpoint must interoperate with the official Python MCP SDK (`mcp>=2.2.0`) `streamable_http_client` without disabling host security middleware via test monkeypatches. | Automated Streamable HTTP integration tests |
| **Reliability** | No leaked `httpx.AsyncClient` sessions; explicit connect/read timeouts; retries restricted to idempotent `GET` transient errors; graceful 503 degradation when store config is absent. | Lifespan tests + `respx` fault-injection tests |
| **Input & Resource Safety** | Strict integer validation (`StrictInt`), bounded string lengths (`<= 100`), bounded pagination (`<= 50`), bounded low-stock scanning, and pure-ASGI rate limiting across `/mcp` and `/api/*`. | Boundary validation & rate-limit tests |
| **Maintainability** | Strict Python typing (`mypy --strict`), formatting (`black`), linting (`ruff`), strict TypeScript (`tsc --noEmit`, `eslint` without `no-explicit-any` suppression). | Automated CI quality gates |
| **Observability** | Structured JSON logs with request correlation ID, path, HTTP method, status code, and duration—explicitly excluding Authorization headers, secrets, and raw bodies. | Logging middleware tests |

*(Note: Quantitative latency SLAs, throughput benchmarks, and horizontal scaling targets are intentionally omitted in Stage A until measured against an authorized live/staging WooCommerce store.)*

---

## 7. Scope Boundaries

### In Scope (Stage A — Initial Production Release)
- Single-merchant self-hosted deployment (1 instance = 1 WooCommerce store).
- Server-side environment variable configuration (`.env` / container env).
- Read-only order listing/lookup, product search/lookup, and low-stock identification.
- Authenticated Streamable HTTP MCP server (`/mcp`) and protected dashboard/API bridge.
- Docker & Docker Compose packaging for single-host deployment.
- Separate Agent Skill documentation/packaging (Phase 6, without embedding runtime or credentials).

### Out of Scope (Explicitly Excluded from Stage A)
- **Write / Mutation Operations:** Order creation, updates, cancellation, refunds; product creation, edits, pricing/inventory updates, deletion; WordPress admin actions.
- **Arbitrary Proxying:** Generic `/api/{anything}` proxy routes, arbitrary WooCommerce endpoints (e.g., `/customers`, `/webhooks`, `/settings`), or arbitrary URL fetching.
- **Built-in LLM / Chat Runtime:** No OpenAI, Gemini, Claude, LangChain, or chat UI inside MerchantOp; external MCP clients/Agent Studio provide agent reasoning.
- **Stage B Multi-Tenant SaaS Infrastructure:** No multi-tenant database, encrypted credential vault, tenant routing, billing, or Redis cluster (unless single-host multi-worker deployment later demonstrates a concrete need for shared rate-limit state).

---

## 8. Acceptance Criteria (Stage A Completion)

MerchantOp Stage A design & implementation are complete only when:
1. `POST /mcp` operates directly at `/mcp` over Streamable HTTP with `ClientSession` initialization, `tools/list` (exact 5 tools), `tools/call` structured outputs, and `isError=True` sanitized failures.
2. Unauthenticated requests to `/mcp` and `/api/*` are rejected with `401`, and configured host-header validation passes without test monkeypatching.
3. All 9 `WooCommerceError` types and Pydantic validation failures map cleanly to sanitized HTTP and MCP errors with zero unhandled 500 tracebacks and zero secret leakage.
4. `WooCommerceClient` uses pooled HTTPX connections, strict `urlparse` HTTPS/localhost validation, and bounded transient retries.
5. Next.js frontend compiles with strict TypeScript types, zero `dangerouslySetInnerHTML`, accurate contract fields, mobile-responsive navigation, and verified server-side-only API bridging.
6. `docker compose config` and `docker compose up --build` build and start healthy non-root backend and frontend containers.
7. Live WooCommerce verification status is truthfully tracked: automated CI runs deterministically offline with `respx`, while live store verification remains explicitly gated on authorized staging credentials.

---

## 9. Known Assumptions, Limitations, and Future Roadmap Boundaries

- **Live WooCommerce Unverified:** As of Phase 1A, no live WooCommerce store has been contacted; all current tests use `respx` mocks. Real WooCommerce edge cases (e.g., redirect behavior, variable products, null fields, `X-WP-Total` header casing) remain to be validated at the Phase 2 live verification gate.
- **Process-Local Rate Limiting:** In-memory rate limiting assumes a single backend worker process (`--workers 1`). Multi-worker or multi-replica deployments would require shared state (deferred unless justified).
- **Stage B Multi-Tenant SaaS Boundary:** Moving from Stage A to Stage B requires a separate architecture milestone introducing a tenant data model, persistent database, encrypted credential vault + KMS/key rotation, per-tenant RBAC/auth, per-tenant rate limiting, tenant-isolation tests, audit logging, and backup/recovery runbooks.
