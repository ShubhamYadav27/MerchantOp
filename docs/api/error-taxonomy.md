# Error Taxonomy — MerchantOp

**Document Status:** Approved Design Baseline (Phase 1A)  
**Scope:** Canonical error mapping across Domain Services, FastAPI `/api/*`, and MCP `/mcp` (`ADR-005`)

---

## 1. Core Error Principles

1. **Zero Secret or Stack Leakage:** Never expose stack traces, Python file paths, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, `MERCHANTOP_*` tokens, `Authorization` headers, or raw upstream WooCommerce HTTP bodies/URLs to REST callers or MCP agents.
2. **Every Layer Typed:** `WooCommerceClient` maps every HTTP/network/parse fault to a subclass of `WooCommerceError`; Service Layer maps upstream schema/type mismatches to `InvalidResponseError`; FastAPI and MCP tools translate those exceptions deterministically.
3. **Protocol-Accurate MCP Errors:** MCP tool failures raise `ToolError` (producing `CallToolResult(isError=True)`) with safe human/agent-readable strings rather than returning `isError=False` JSON payloads.

---

## 2. Canonical Error Mapping Matrix

| Category | Domain / Framework Exception | REST HTTP Status | Canonical REST Payload (`code` / `message`) | MCP Behavior | Retryable (Client / Upstream)? | Internal Logging Behavior | Agent Visibility |
| :--- | :--- | :---: | :--- | :--- | :--- | :--- | :--- |
| **Configuration Error** | `ConfigurationError` (missing config, non-HTTPS prod URL, or `3xx` store redirect) | `503` | `{"code": "CONFIGURATION_ERROR", "message": "Merchant connector is misconfigured or not configured.", "request_id": "..."}` | `ToolError` (`isError=True`): `"Merchant API is misconfigured."` | No (operator fix required) | `ERROR`: log safe reason (e.g. missing store URL/HTTPS check failed/redirect received), **never** log key/secret values | Safe generic config notice only |
| **Authentication Error (Client -> MerchantOp)** | `HTTPException` / ASGI Auth Guard | `401` | `{"code": "UNAUTHORIZED", "message": "Authentication required.", "request_id": "..."}` (+ `WWW-Authenticate: Bearer` on `/mcp`) | HTTP `401` at transport edge before MCP tool dispatch | Only after fixing client token | `WARNING`: log `request_id`, `path`, `status=401`; **never** log supplied token | Transport-level auth failure only |
| **Authorization Error (Client -> MerchantOp)** | `HTTPException` / Dashboard / Origin AuthZ Guard | `403` | `{"code": "FORBIDDEN", "message": "Access forbidden.", "request_id": "..."}` | HTTP `403` at transport/origin edge before MCP tool dispatch | No | `WARNING`: log `request_id`, `path`, `status=403` | Transport-level authZ failure only |
| **Upstream Authentication Error (MerchantOp -> WooCommerce)** | `AuthenticationError` (upstream `401`) | `502` | `{"code": "UPSTREAM_AUTH_FAILED", "message": "Merchant API authentication failed.", "request_id": "..."}` | `ToolError` (`isError=True`): `"Merchant API authentication failed."` | No (store key invalid/revoked) | `ERROR`: log `request_id` and upstream status `401`; **never** log Basic Auth header or keys | Safe message only |
| **Upstream Authorization Error (WooCommerce `403`)** | `AuthorizationError` (upstream `403`) | `502` | `{"code": "UPSTREAM_ACCESS_DENIED", "message": "Merchant API access is forbidden.", "request_id": "..."}` | `ToolError` (`isError=True`): `"Merchant API access is forbidden."` | No | `ERROR`: log `request_id` and upstream status `403` | Safe message only |
| **Validation Error** | FastAPI `RequestValidationError` / Pydantic `ValidationError` (on inputs) / `ValueError` | `422` (REST) | `{"code": "VALIDATION_ERROR", "message": "Invalid request parameters.", "details": [<sanitized field errors>], "request_id": "..."}` | FastMCP Pydantic validation -> `CallToolResult(isError=True)` describing invalid parameter bounds | Only after correcting input args | `INFO`: log `request_id`, `status=422` (no sensitive values) | Safe parameter validation guidance |
| **Resource Not Found** | `NotFoundError` (upstream `404`) | `404` | `{"code": "NOT_FOUND", "message": "The requested merchant resource was not found.", "request_id": "..."}` | `ToolError` (`isError=True`): `"The requested merchant resource was not found."` | No | `INFO`: log `request_id`, resource type/status `404` | Safe not-found message |
| **MerchantOp Rate Limit** | ASGI Rate Limiter (`RateLimitMiddleware`) | `429` | `{"code": "RATE_LIMIT_EXCEEDED", "message": "MerchantOp rate limit exceeded. Please retry later.", "request_id": "..."}` (+ `Retry-After` header) | HTTP `429` at ASGI edge (+ `Retry-After`) before MCP dispatch | Yes, after `Retry-After` window | `WARNING`: log `request_id`, `path`, `status=429` | Safe rate-limit notice |
| **WooCommerce Upstream Rate Limit** | `RateLimitError` (upstream `429` after bounded retries) | `429` | `{"code": "UPSTREAM_RATE_LIMIT", "message": "Merchant API rate limit reached.", "request_id": "..."}` | `ToolError` (`isError=True`): `"Merchant API rate limit reached."` | Yes, after backoff | `WARNING`: log `request_id`, upstream `429` + `Retry-After` seconds | Safe rate-limit message |
| **Timeout Error** | `TimeoutError` (`httpx.TimeoutException` after retries) | `504` | `{"code": "UPSTREAM_TIMEOUT", "message": "Merchant API request timed out.", "request_id": "..."}` | `ToolError` (`isError=True`): `"Merchant API request timed out."` | Yes (transient `GET` only) | `WARNING`/`ERROR`: log `request_id`, timeout duration | Safe timeout notice |
| **Connection / Upstream 5xx / Malformed Payload** | `ConnectionError`, `UpstreamServerError`, `InvalidResponseError` | `502` | `{"code": "UPSTREAM_UNAVAILABLE", "message": "Merchant API is temporarily unavailable.", "request_id": "..."}` (or `"Merchant API returned an invalid response."` for `InvalidResponseError`) | `ToolError` (`isError=True`): `"Unable to connect to merchant API."` / `"Merchant API is temporarily unavailable."` / `"Merchant API returned an invalid response."` | Yes for `ConnectionError`/`5xx`; No for schema corruption | `ERROR`: log `request_id`, exception class, upstream status code (never raw payload body) | Safe generic availability/response error |
| **Internal Unhandled Error** | Unexpected `Exception` | `500` | `{"code": "INTERNAL_ERROR", "message": "An unexpected internal error occurred.", "request_id": "..."}` | `UnexpectedToolError` / `ToolError` (`isError=True`): `"An unexpected error occurred while communicating with the Merchant API."` | Maybe | `ERROR`: log `request_id` + server-side exception info (redacting any env/header strings) | Generic fallback only — **zero** traceback details |

*(Note: Per Phase 1B Decision D, upstream WooCommerce `401` (`AuthenticationError`) and `403` (`AuthorizationError`) always map to MerchantOp HTTP **`502`** (`UPSTREAM_AUTH_FAILED` and `UPSTREAM_ACCESS_DENIED`), keeping them strictly distinct from MerchantOp's own client `401` (`UNAUTHORIZED`) and `403` (`FORBIDDEN`) responses. This supersedes the legacy `401`/`403` pass-through handlers in `backend/app/main.py:83-90`.)*

---

## 3. Rules on Details Exposed to AI Agents & UI

- **Allowed in Agent (`isError=True`) Responses:**
  - Exact parameter validation issues (e.g., `"per_page must be <= 50"`, `"order_id must be > 0"`).
  - High-level safe error category message from `safe_error_message()`.
- **Strictly Forbidden in Agent or UI Responses:**
  - `WOOCOMMERCE_STORE_URL` host/path details in unauthenticated or agent error strings (except operator-facing `/ready` / connection diagnostic messages when authenticated on the dashboard).
  - `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`, `MERCHANTOP_*` tokens.
  - Raw WooCommerce HTML error pages, WordPress PHP warnings, or unvalidated JSON fields.
  - Python stack traces, module paths, or `httpx` exception URLs.
- **Implementation Status (Through Phase 5A):**
  - FastAPI REST `/api/*` error handlers, `InvalidResponseError` payload guards, `request_id` envelopes, and sanitized error logging are **implemented** (`backend/app/main.py`, `backend/app/services/*`, `backend/app/security/correlation.py`).
  - Pure-ASGI `AuthMiddleware` returns `{"error": "Unauthorized", "code": "UNAUTHORIZED"}` (`401`) and `RateLimitMiddleware` returns `{"error": "Rate limit exceeded", "code": "RATE_LIMIT_EXCEEDED"}` (`429` + `Retry-After`), both with `X-Request-ID`.
  - **Implemented (Phase 3):** MCP tool execution translates domain/upstream faults via `ToolError(safe_error_message(exc))` (`CallToolResult(isError=True)`) in `backend/app/mcp/tools.py` and `backend/app/mcp/schemas.py`.
  - **Implemented (Phase 4):** Frontend `frontend/src/lib/api.ts` parses structured backend error payloads (`code`, `message`, `request_id`) safely without exposing raw `res.text()`, credentials, or stack traces.
