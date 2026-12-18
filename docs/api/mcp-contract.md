# MCP Contract — MerchantOp

**Document Status:** Implemented Contract (Phases 2B & 3 Complete; `backend/app/mcp/tools.py`, `backend/app/main.py`, `backend/app/config.py`)  
**MCP Server Name:** `MerchantOp`  
**Transport:** Streamable HTTP (`mcp>=2.2.0`) — No legacy SSE (`/sse`), no WebSockets  
**Canonical Endpoint:** `/mcp` (`POST`, `GET`, `DELETE` served directly via `Route("/mcp", endpoint=mcp_asgi_app)` with `streamable_http_path="/mcp"`; legacy `/mcp/mcp` double mount removed and returns `404 Not Found`.)  
**Whitespace Rule:** Non-empty string filters (`search`, `status`) trim surrounding whitespace; empty (`""`) and whitespace-only (`"   "`) strings are rejected (`isError=True`) rather than silently coerced to `None`.

---

## 1. Protocol, Routing, Security, & Discovery

- **Endpoint & Methods:** `POST /mcp`, `GET /mcp`, `DELETE /mcp` routed directly via `Route("/mcp", endpoint=mcp_asgi_app)` to `MCPServer.streamable_http_app(streamable_http_path="/mcp", transport_security=...)` (`ADR-004`). Legacy `/mcp/mcp` returns HTTP `404`.
- **Authentication (`ADR-002`):** Every request to `/mcp` MUST supply `Authorization: Bearer <MERCHANTOP_MCP_API_KEY>` (or optional secondary rotation key). Missing or invalid tokens fail with HTTP `401 Unauthorized` before touching `StreamableHTTPSessionManager`.
- **Host / Origin Validation (`ADR-004`):** `TransportSecuritySettings` (`enable_dns_rebinding_protection=True`) validates `Host` and `Origin` against `MERCHANTOP_MCP_ALLOWED_HOSTS` and `MERCHANTOP_MCP_ALLOWED_ORIGINS`. Invalid hosts receive HTTP `421 Misdirected Request`; invalid origins receive HTTP `403`.
- **Tool Discovery (`tools/list`):** Returns **exactly five tools** (`list_orders`, `get_order`, `search_products`, `get_product`, `low_stock_products`), each including:
  - `inputSchema` (JSON Schema generated from Pydantic `StrictInt` / `StrictStr` / `Field`)
  - `outputSchema` (JSON Schema generated from Pydantic return models)
  - `annotations`: `{"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": true}`
- **Tool Execution (`tools/call`):**
  - Success: Returns `CallToolResult(isError=False)` with structured `structuredContent` matching `outputSchema` and serialized JSON `TextContent`.
  - Failure: Invalid arguments or domain/upstream failures return `CallToolResult(isError=True)` (via FastMCP validation or `ToolError(safe_error_message(exc))`) with a sanitized error string (`docs/api/error-taxonomy.md`).
- **Read-Only Boundary:** No order/product/inventory mutations, no customer/user/admin endpoints, no arbitrary WooCommerce paths, and no arbitrary URL fetching.

---

## 2. Shared Output Schemas

- **`PaginatedResponse[T]`:**
  - `items: list[T]`
  - `page: int` (`>= 1`)
  - `per_page: int` (`1..50`)
  - `total_items: int | None` (from WooCommerce `X-WP-Total` header when provided)
  - `total_pages: int | None` (from WooCommerce `X-WP-TotalPages` header when provided)
- **PII Guarantees:** `OrderSummary`, `Order`, `OrderLineItem`, `ProductSummary`, and `Product` enforce `ConfigDict(extra="ignore")` and omit `billing`, `shipping`, `email`, `phone`, physical addresses, IP addresses, user agents, `meta_data`, and raw payment tokens.

---

## 3. Tool Specifications (Exact Five-Tool Inventory)

### Tool 1: `list_orders`
- **Purpose:** Retrieve a paginated list of normalized, PII-stripped order summaries with optional status and text filtering.
- **Permission & Read-Only:** Requires valid MCP Bearer token; read-only (`GET /orders`).
- **Parameters:**
  | Name | Type | Required | Constraints | Default | Description |
  | :--- | :--- | :---: | :--- | :---: | :--- |
  | `page` | `StrictInt` | No | `ge=1` | `1` | 1-based page index |
  | `per_page` | `StrictInt` | No | `ge=1, le=50` | `10` | Items per page (max 50) |
  | `status` | `str \| None` | No | `min_length=1, max_length=50, pattern="^[a-z0-9_-]+$"` | `None` | Optional WooCommerce order status (e.g. `processing`, `completed`) |
  | `search` | `str \| None` | No | `min_length=1, max_length=100` | `None` | Optional WooCommerce order search string *(replaces `search_query`)* |
- **Output Schema:** `PaginatedResponse[OrderSummary]` (`id`, `status`, `currency`, `total`, `date_created`, `line_items_count`).
- **Pagination Behavior:** Forwards `page` and `per_page` (capped at `50`) to WooCommerce `GET /orders`; attaches `total_items` and `total_pages` when headers are present.
- **PII Considerations:** Drops `billing`, `shipping`, customer `email`/`phone`, and `meta_data`.
- **Example Invocation:**
  ```json
  {"name": "list_orders", "arguments": {"page": 1, "per_page": 10, "status": "completed"}}
  ```
- **Example Success Output (`structuredContent`):**
  ```json
  {
    "items": [
      {
        "id": 101,
        "status": "completed",
        "currency": "USD",
        "total": "55.00",
        "date_created": "2026-10-01T12:00:00",
        "line_items_count": 2
      }
    ],
    "page": 1,
    "per_page": 10,
    "total_items": 1,
    "total_pages": 1
  }
  ```
- **Error Behavior:** Invalid types/bounds -> `isError=True` validation error; upstream 401/429/5xx/timeout -> `ToolError` (`isError=True`) with sanitized message.

---

### Tool 2: `get_order`
- **Purpose:** Retrieve normalized, PII-stripped details and line items for a single order by ID.
- **Permission & Read-Only:** Requires valid MCP Bearer token; read-only (`GET /orders/{order_id}`).
- **Parameters:**
  | Name | Type | Required | Constraints | Default | Description |
  | :--- | :--- | :---: | :--- | :---: | :--- |
  | `order_id` | `StrictInt` | Yes | `gt=0` | — | Positive integer WooCommerce order ID |
- **Output Schema:** `Order` (`id`, `status`, `currency`, `total`, `date_created`, `date_modified`, `payment_method`, `payment_method_title`, `customer_id`, `line_items: list[OrderLineItem]`, computed `line_items_count`).
- **Pagination Behavior:** Not applicable (single resource).
- **PII Considerations:** Retains numeric `customer_id` (relational reference only; `0` for guest orders) and `payment_method_title`; drops `billing`, `shipping`, `email`, `phone`, `customer_ip_address`, `transaction_id`, and `meta_data`.
- **Example Invocation:**
  ```json
  {"name": "get_order", "arguments": {"order_id": 101}}
  ```
- **Example Success Output (`structuredContent`):**
  ```json
  {
    "id": 101,
    "status": "completed",
    "currency": "USD",
    "total": "55.00",
    "date_created": "2026-10-01T12:00:00",
    "date_modified": "2026-10-01T12:05:00",
    "payment_method": "card",
    "payment_method_title": "Credit Card",
    "customer_id": 12,
    "line_items": [
      {"product_id": 40, "name": "Ceramic Mug", "quantity": 2, "total": "55.00"}
    ],
    "line_items_count": 2
  }
  ```
- **Error Behavior:** `order_id <= 0` or float -> `isError=True`; WooCommerce 404 -> `ToolError` (`isError=True`): `"The requested merchant resource was not found."`

---

### Tool 3: `search_products`
- **Purpose:** Search or list the merchant product catalog with optional keyword filtering and pagination. *(Note: REST `GET /api/products` retains its existing `query` parameter.)*
- **Permission & Read-Only:** Requires valid MCP Bearer token; read-only (`GET /products`).
- **Parameters:**
  | Name | Type | Required | Constraints | Default | Description |
  | :--- | :--- | :---: | :--- | :---: | :--- |
  | `search` | `StrictStr \| None` | No | `min_length=1, max_length=100` (trimmed non-empty) | `None` | Optional non-empty product search filter |
  | `page` | `StrictInt` | No | `ge=1` | `1` | 1-based page index |
  | `per_page` | `StrictInt` | No | `ge=1, le=50` | `10` | Items per page (max 50) |
- **Output Schema:** `PaginatedResponse[ProductSummary]` (`id`, `name`, `sku`, `price`, `stock_status`, `stock_quantity: int | float | None`, `status`).
- **Pagination Behavior:** Forwards optional `search`, `page`, and `per_page` (capped at `50`) to WooCommerce `GET /products`.
- **PII Considerations:** Product catalog data only; strips `meta_data` and internal notes.
- **Example Invocation:**
  ```json
  {"name": "search_products", "arguments": {"search": "laptop", "page": 1, "per_page": 10}}
  ```
- **Example Success Output (`structuredContent`):**
  ```json
  {
    "items": [
      {
        "id": 202,
        "name": "Pro Laptop 14",
        "sku": "LPT-14",
        "price": "1200.00",
        "stock_status": "instock",
        "stock_quantity": 8,
        "status": "publish"
      }
    ],
    "page": 1,
    "per_page": 10,
    "total_items": 1,
    "total_pages": 1
  }
  ```
- **Error Behavior:** Blank/oversized `search` or bad pagination -> `isError=True`; upstream failure -> `ToolError` (`isError=True`).

---

### Tool 4: `get_product`
- **Purpose:** Retrieve normalized pricing, stock management flags, and stock quantity for one product by ID.
- **Permission & Read-Only:** Requires valid MCP Bearer token; read-only (`GET /products/{product_id}`).
- **Parameters:**
  | Name | Type | Required | Constraints | Default | Description |
  | :--- | :--- | :---: | :--- | :---: | :--- |
  | `product_id` | `StrictInt` | Yes | `gt=0` | — | Positive integer WooCommerce product ID |
- **Output Schema:** `Product` (`id`, `name`, `sku`, `price`, `regular_price`, `sale_price`, `manage_stock`, `stock_status`, `stock_quantity`, `status`, `date_created`, `date_modified`). *(Excludes raw HTML `description`.)*
- **Pagination Behavior:** Not applicable (single resource).
- **PII Considerations:** None (catalog entity); drops `meta_data` and unmodeled fields.
- **Example Invocation:**
  ```json
  {"name": "get_product", "arguments": {"product_id": 202}}
  ```
- **Example Success Output (`structuredContent`):**
  ```json
  {
    "id": 202,
    "name": "Pro Laptop 14",
    "sku": "LPT-14",
    "price": "1200.00",
    "regular_price": "1299.00",
    "sale_price": "1200.00",
    "manage_stock": true,
    "stock_status": "instock",
    "stock_quantity": 8,
    "status": "publish",
    "date_created": "2026-09-15T09:00:00",
    "date_modified": "2026-09-20T14:30:00"
  }
  ```
- **Error Behavior:** `product_id <= 0` -> `isError=True`; 404 -> `ToolError` (`isError=True`): `"The requested merchant resource was not found."`

---

### Tool 5: `low_stock_products`
- **Purpose:** Identify managed-stock products whose numeric `stock_quantity` is **at or below (`<=`)** the specified `threshold` across a bounded catalog scan.
- **Permission & Read-Only:** Requires valid MCP Bearer token; read-only (`GET /products`).
- **Parameters:**
  | Name | Type | Required | Constraints | Default | Description |
  | :--- | :--- | :---: | :--- | :---: | :--- |
  | `threshold` | `StrictInt` | No | `ge=0, le=100` | `5` | Inclusive upper bound for low stock (`0 <= threshold <= 100`) |
- **Output Schema:** `LowStockResponse` (`items: list[ProductSummary]`, `page: int = 1`, `per_page: int = 50`, `total_items: int | None` from catalog headers, `total_pages: int | None` from catalog headers, `scanned_items: int`, `scanned_pages: int`, `truncated: bool`).
- **Pagination & Filtering Behavior (`ADR-007`):**
  - Uses **bounded multi-page scanning**: fetches up to **5 pages** at `per_page=50` (maximum **250 scanned products** per invocation), respecting WooCommerce `X-WP-TotalPages` and stopping immediately if an empty or partial (`< 50`) page is returned.
  - Includes only products where `manage_stock is True`, `stock_quantity is not None`, `stock_quantity` is a finite number (`int`, finite `float`, or finite numeric string, excluding booleans and non-finite values), and `stock_quantity <= threshold`.
  - Sets `truncated=True` whenever catalog pages exceed 5 (`total_pages > 5` or page 5 returns a full 50 items when more pages remain) so the agent knows results reflect the first 250 catalog items rather than an exhaustive store export.
- **PII Considerations:** Product catalog data only; strips `meta_data`.
- **Example Invocation:**
  ```json
  {"name": "low_stock_products", "arguments": {"threshold": 5}}
  ```
- **Example Success Output (`structuredContent`):**
  ```json
  {
    "items": [
      {
        "id": 303,
        "name": "Wireless Mouse",
        "sku": "MSE-01",
        "price": "29.99",
        "stock_status": "instock",
        "stock_quantity": 2,
        "status": "publish"
      }
    ],
    "page": 1,
    "per_page": 50,
    "total_items": 42,
    "total_pages": 1,
    "scanned_items": 42,
    "scanned_pages": 1,
    "truncated": false
  }
  ```
- **Error Behavior:** `threshold < 0` or `> 100` or float -> `isError=True`; upstream error -> `ToolError` (`isError=True`).
