# ADR-005: Canonical API Contracts, Validation, and Error Semantics

## 1. Status
Accepted (Phases 2B & 3 Implemented: canonical REST `/api/*` bounds, `502`/`503`/`504`/`429`/`422`/`500` error taxonomy, `Order.line_items_count` `@computed_field`, `X-WP-Total*` headers, `LowStockResponse` with `int | float | None` stock, canonical MCP `search` on `list_orders` and `search_products`, `ToolAnnotations`, `BaseModel` structured output, and `ToolError` `isError=True`; Phase 4 Pending: Frontend TS/UI contract alignment)

## 2. Context
Phase 0 audit identified several contract inconsistencies across layers:
1. **Parameter & Bounds Drift:**
   - `list_orders` uses `search_query` in `mcp/tools.py:42`, `search` in `api/router.py:37`, and `search` in `docs/mcp-tools.md:11` / `mcp-tools/page.tsx:6`.
   - `search_products.query` is required (`...`) with no `min_length` in `mcp/tools.py:78`, optional in `api/router.py:55`, and documented as optional in `docs/mcp-tools.md:50`.
   - `low_stock_products.threshold` is `ge=0, le=10000` in `mcp/tools.py:115`, unbounded in `api/router.py:65`, `1..100` in `frontend/src/app/products/low-stock/page.tsx:33-34` and `docs/mcp-tools.md:93`.
   - Low-stock logic is `qty <= threshold` ("at or below") in `services/products.py:86` and `tools.py:111`, while `docs/mcp-tools.md:91`, `docs/frontend.md:20`, and `mcp-tools/page.tsx:33` say "strictly below".
2. **Model & Serialization Drift:**
   - `Order` lacks `shipping_total` and `OrderLineItem` lacks `id`, yet `orders/[id]/page.tsx:55,83` reads both.
   - `Order.line_items_count` uses `@property` (`models/orders.py:38`), so it is omitted from JSON output.
   - `PaginatedResponse.total_items` / `total_pages` are always `None` because `X-WP-Total` / `X-WP-TotalPages` headers are ignored.
   - `Product` lacks `description`, yet `products/[id]/page.tsx:83` tries to render `product.description` with `dangerouslySetInnerHTML`.
3. **Inconsistent Error Handling:**
   - `/api/*` only catches 4 of 9 `WooCommerceError`s (`main.py:71-90`); upstream `429`, `5xx`, timeouts, connection failures, and malformed JSON/Pydantic `ValidationError` return unhandled HTTP 500.
   - MCP tools return `json.dumps({"error": ...})` with `isError=False`, masking execution errors at the MCP protocol layer.

## 3. Problem
How should MerchantOp establish a single canonical data, validation, and error contract shared across `WooCommerceClient`, domain services, FastAPI `/api/*`, MCP tools, and the Next.js frontend?

## 4. Options Considered

### Option A: Separate Tool-Specific & UI-Specific Schemas
- **Rejected:** Duplicates validation, causes drift between MCP and dashboard behavior, and increases testing surface.

### Option B: Shared Canonical Service Contracts + Protocol-Native Adapters
- **Selected:** Domain services (`OrderService`, `ProductService`) own all normalization, PII stripping, pagination metadata, and validation invariants; FastAPI `/api/*` and MCP `/mcp` are thin, strictly typed protocol adapters over the same models and shared validation bounds.

## 5. Decision

### 5.1 Canonical Domain Models
- `PaginatedResponse[T]`: `items: list[T]`, `page: int`, `per_page: int`, `total_items: int | None = None`, `total_pages: int | None = None` (populated whenever WooCommerce returns `X-WP-Total` / `X-WP-TotalPages`).
- `LowStockResponse` (extends/specializes `PaginatedResponse[ProductSummary]` or adds optional scan fields on low-stock results): `items: list[ProductSummary]`, `page: int = 1`, `per_page: int = 50`, `total_items: int | None = None`, `total_pages: int | None = None`, `scanned_items: int`, `scanned_pages: int`, `truncated: bool` (`ADR-007`).
- `OrderSummary`: `id`, `status`, `currency`, `total`, `date_created`, `line_items_count`.
- `OrderLineItem`: `product_id`, `name`, `quantity`, `total` (no `id` required; frontend keys on `product_id` + index).
- `Order`: `id`, `status`, `currency`, `total`, `date_created`, `date_modified`, `payment_method`, `payment_method_title`, `customer_id`, `line_items`, plus `@computed_field` `line_items_count` for consistent JSON serialization. (No `shipping_total`, no billing/shipping PII.)
- `ProductSummary`: `id`, `name`, `sku`, `price`, `stock_status`, `stock_quantity`, `status`.
- `Product`: `id`, `name`, `sku`, `price`, `regular_price`, `sale_price`, `manage_stock`, `stock_status`, `stock_quantity`, `status`, `date_created`, `date_modified`. (No raw HTML `description` field—eliminates stored HTML/XSS risk and preserves clean normalized output.)

### 5.2 Canonical Parameters & Validation Bounds (Identical Across MCP & `/api/*`)
1. `list_orders`:
   - `page: StrictInt` (`>= 1`, default `1`)
   - `per_page: StrictInt` (`1 <= per_page <= 50`, default `10`)
   - `status: OrderStatus | str | None` (optional, trimmed, `max_length=50`, allowlisted/validated characters `^[a-z0-9_-]+$`)
   - `search: str | None` (optional, `max_length=100`) — **canonicalize on `search` everywhere**, removing the `search_query` vs `search` split.
2. `get_order`:
   - `order_id: StrictInt` (`> 0`)
3. `search_products`:
   - `search: StrictStr | None` (optional, trimmed non-empty, `min_length=1`, `max_length=100`) on MCP `search_products`; REST `/api/products` preserves `query: str | None` (`max_length=100`).
   - `page: StrictInt` (`>= 1`, default `1`)
   - `per_page: StrictInt` (`1 <= per_page <= 50`, default `10`)
4. `get_product`:
   - `product_id: StrictInt` (`> 0`)
5. `low_stock_products`:
   - `threshold: StrictInt` (`0 <= threshold <= 100`, default `5`) — **at or below (`<= threshold`)** everywhere (including `0` for out-of-stock managed items, capped at `100` across MCP, `/api/*`, UI, and docs).
   - **Bounded Multi-Page Scanning (`ADR-007`):** Scans up to **5 pages** at `per_page=50` (maximum **250 products** per invocation), stops early when WooCommerce `X-WP-TotalPages` or an empty/short page is reached, returns matching low-stock products only, and sets `truncated`, `scanned_items`, and `scanned_pages` explicitly.

### 5.3 Canonical Error Envelope & MCP Error Semantics
- **REST `/api/*` Error Shape:** Every handled error returns structured JSON:
  ```json
  {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Merchant API rate limit reached.",
    "request_id": "..."
  }
  ```
  covering **all 9 `WooCommerceError` subclasses** (mapping upstream WooCommerce `401`/`403` to MerchantOp HTTP **`502`** `UPSTREAM_AUTH_FAILED` / `UPSTREAM_ACCESS_DENIED`, keeping MerchantOp's own client `401`/`403` strictly separate, and mapping `3xx` redirects to `ConfigurationError` `503`), plus FastAPI `RequestValidationError` (`422`) and fallback `500` (`INTERNAL_ERROR`) — see `docs/api/error-taxonomy.md`.
- **MCP `/mcp` Responses:**
  - Success: Return Pydantic models directly so `mcp==2.2.0` emits `structuredContent`, `outputSchema`, and JSON text content cleanly, annotated with `ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)`.
  - Execution Failures: Raise `mcp.server.mcpserver.exceptions.ToolError(safe_error_message(exc))` so MCP returns **`CallToolResult(isError=True)`** with sanitized human/agent-readable messages (never raw exceptions or `isError=False` fake-success payloads).
  - Input Validation Failures: Handled by FastMCP Pydantic validation -> `CallToolResult(isError=True)` (or JSON-RPC invalid params) without hitting `WooCommerceClient`.

## 6. Rationale
- Unifying `search` (on `list_orders`), `0..100` `<=` semantics (on `low_stock_products`), and `Order`/`Product` schemas eliminates every contract discrepancy found in Phase 0.
- Using `BaseModel` return types and `ToolError` aligns with `mcp==2.2.0`'s native `Tool.run` behavior (verified in SDK source inspection), giving Agent Studio both machine-readable `structuredContent` and unambiguous `isError=True` signals.
- Eliminating `shipping_total`, `item.id`, and `dangerouslySetInnerHTML` removes broken UI values and XSS risk at once.

## 7. Trade-offs
- Changing `list_orders` MCP parameter from `search_query` to `search` and changing MCP error return from `isError=False` JSON string to `ToolError` (`isError=True`) is a breaking contract change for existing Phase 4-8 unit/integration tests (`test_mcp_tools.py`, `test_mcp_integration.py`), which must be updated cleanly in Phase 3.
- Capping `threshold` at `100` across both REST and MCP aligns with UI/security docs while preventing huge threshold sweeps; merchants needing >100 thresholds would require a conscious config/design update.

## 8. Security Implications
- Strict bounds (`StrictInt`, `le=50`, `max_length=100`, `le=100`, regex-validated `status`) prevent type coercion bugs, query amplification, and upstream abuse equally on `/mcp` and `/api/*`.
- Removing `product.description` + `dangerouslySetInnerHTML` eliminates stored XSS from compromised WooCommerce catalog content.
- Uniform sanitized error handling prevents stack traces, upstream HTML/JSON, and credentials from escaping either REST or MCP.

## 9. Consequences
- Phase 2 implements complete FastAPI exception handlers, `ValidationError` -> `InvalidResponseError` wrapping, `X-WP-Total*` header parsing, and `@computed_field`.
- Phase 3 updates `backend/app/mcp/tools.py` and MCP tests to `search`, `ToolAnnotations`, `BaseModel` outputs, and `ToolError` (`isError=True`).
- Phase 4 updates Next.js pages/types to match the exact `Order`/`Product`/`PaginatedResponse` contracts.

## 10. Acceptance Criteria
1. All 5 MCP tools expose matching parameter names, types, `ToolAnnotations(readOnlyHint=True)`, and `outputSchema` per `docs/api/mcp-contract.md`.
2. REST `/api/*` endpoints enforce identical bounds and return `422` for out-of-range inputs (`page=0`, `per_page=51`, `threshold=-1`, `threshold=101`, `order_id=0`).
3. Every `WooCommerceError` subclass maps to its exact HTTP status in `docs/api/error-taxonomy.md` and `CallToolResult(isError=True)` in MCP.
4. Frontend renders 100% of fields present in `Order`, `OrderSummary`, `Product`, `ProductSummary`, and `PaginatedResponse` without `undefined` fields or `dangerouslySetInnerHTML`.
