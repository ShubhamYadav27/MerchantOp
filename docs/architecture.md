# Architecture

MerchantOp is a secure, self-hosted, single-merchant read-only gateway between an Agent/MCP Client and a WooCommerce store.

## System Architecture

```mermaid
flowchart TD
    Agent[Agent / MCP Client]
    Server[MerchantOp FastAPI + MCP Server]
    Middleware[CorrelationLogging -> RateLimit -> Auth Middleware]
    Registry[MCP Tool Registry /mcp]
    ApiRouter[Controlled REST API /api/*]
    Service[Domain Service Layer]
    Client[Read-Only WooCommerce Client]
    WooCommerce[WooCommerce REST API]
    Frontend[Next.js Verification UI]

    Agent -- "Streamable HTTP + Bearer Auth (/mcp)" --> Middleware
    Frontend -- "Server-side X-Internal-API-Key (/api/*)" --> Middleware
    Middleware --> Registry
    Middleware --> ApiRouter
    Registry --> Service
    ApiRouter --> Service
    Service --> Client
    Client -- "HTTPS GET-only (no redirects)" --> WooCommerce
```

## Architecture Principles

- **Transport Protocol**: MCP uses Streamable HTTP exclusively at canonical `/mcp` (`POST`, `GET`, `DELETE`); legacy `/mcp/mcp` has been removed (`404`) and legacy `/sse` is not implemented.
- **Security Middleware Chain (Implemented Phase 2A/3)**: Pure-ASGI middlewares wrap outermost-first as `CorrelationLoggingMiddleware -> RateLimitMiddleware -> AuthMiddleware -> FastAPI/MCP app`.
  - `/mcp` enforces fail-closed Bearer auth (`MERCHANTOP_MCP_API_KEY` + optional `_SECONDARY` rotation) and MCP `TransportSecuritySettings` (`MERCHANTOP_MCP_ALLOWED_HOSTS` / `MERCHANTOP_MCP_ALLOWED_ORIGINS`).
  - `/api/*` enforces fail-closed `X-Internal-API-Key` authentication; `/health` and `/ready` remain unauthenticated and exempt from rate limiting.
  - Sliding-window rate limiting respects optional `MERCHANTOP_TRUSTED_PROXIES` CIDR rules and evicts stale buckets.
- **Reliability & WooCommerce Client (Implemented Phase 2B)**: Lifespan-managed shared `httpx.AsyncClient`, strict `urlparse` HTTPS/loopback validation, `follow_redirects=False` (`3xx` raises `ConfigurationError`), bounded transient `GET` retries (`<= 5`), `Retry-After` capping, typed upstream error mapping, bounded 5-page/250-item low-stock scanning, and finite numeric stock handling (`int | float | None`). *(Note `P5A-SEC-01`: `validate_store_url()` validates URL syntax only without private-IP blocking or DNS-rebinding defense; configure only trusted operator-controlled domains.)*
- **MCP Protocol Contract (Implemented Phase 3)**: Exactly 5 read-only tools expose `ToolAnnotations`, strict `StrictInt`/`StrictStr` validation, Pydantic `outputSchema`/`structuredContent`, and official `ToolError` (`isError=True`).
- **Frontend Role (Implemented Phase 4)**: Next.js 16 serves as a human-facing verification UI protected by signed `HttpOnly` session cookies (`v1$scrypt` + HMAC-SHA256) and CSRF checks, calling controlled server-side `/api/*` routes (never `/mcp` or WooCommerce directly).
- **Credential Security & PII Minimization**: All WooCommerce secrets remain server-side (supporting env vars and `*_FILE` paths); domain models drop customer emails, phones, and billing/shipping addresses.

See [docs/architecture/system-design.md](architecture/system-design.md), [docs/architecture/data-flow.md](architecture/data-flow.md), and [docs/architecture/ADRs/](architecture/ADRs/ADR-001-deployment-model.md) for detailed design records.

## Implementation Status vs. Planned Roadmap
- **Implemented (Phases 1–4 & Phase 5A):** Core backend security middleware (`Phase 2A`), WooCommerce reliability & error taxonomy (`Phase 2B`), canonical `/mcp` routing & contracts (`Phase 3`), dashboard cookie auth, CSRF, diagnostics & strict UI contracts (`Phase 4`), and offline live-test isolation + staging guide (`Phase 5A`). *(Live WooCommerce integration remains **NOT VERIFIED**.)*
- **Planned (Not Started):** Phase 5B (authorized live staging & security verification), Phase 6 (Agent Skill packaging), and Phase 7 (Dockerfiles, Compose hardening, and CI).
