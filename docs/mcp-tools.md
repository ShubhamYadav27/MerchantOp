# MCP Tool Documentation

The MerchantOp MCP Server exports exactly five read-only tools over Streamable HTTP at `/mcp` (requiring `Authorization: Bearer <MERCHANTOP_MCP_API_KEY>`).

All five tools expose `ToolAnnotations(readOnlyHint=true, destructiveHint=false, idempotentHint=true, openWorldHint=true)`, return typed structured outputs matching Pydantic `outputSchema`, reject empty or whitespace-only string filters (trimming surrounding whitespace on non-empty values), and signal validation or upstream errors via MCP `ToolError` (`isError=true`).

## 1. list_orders
- **Purpose**: Retrieve a paginated list of normalized, PII-stripped order summaries with optional status and search filters.
- **Inputs**:
  - `page` (`StrictInt`, default: `1`, min: `1`)
  - `per_page` (`StrictInt`, default: `10`, min: `1`, max: `50`)
  - `status` (`StrictStr | None`, optional, trimmed `1..50`, pattern `^[a-z0-9_-]+$`)
  - `search` (`StrictStr | None`, optional, trimmed `1..100`; replaces legacy `search_query`)
- **Validation boundaries**: Rejects booleans, floats, numeric strings for integer fields, `page < 1`, `per_page > 50`, empty/whitespace-only filters, and invalid status values.
- **Output shape**: `PaginatedResponse[OrderSummary]` containing `id`, `status`, `currency`, `total`, `date_created`, `line_items_count`, plus `page`, `per_page`, `total_items`, and `total_pages`.
- **Example Request**: `{"page": 1, "per_page": 5, "status": "completed"}`
- **Example Response (`structuredContent`)**:
  ```json
  {
    "items": [{"id": 101, "status": "completed", "total": "55.00", "currency": "USD", "line_items_count": 2}],
    "page": 1,
    "per_page": 5,
    "total_items": 1,
    "total_pages": 1
  }
  ```
- **Errors**: Input and upstream errors return `CallToolResult(isError=True)` with sanitized safe messages.
- **Limitations**: Strips all customer identities, emails, phones, and billing/shipping addresses.

## 2. get_order
- **Purpose**: Retrieve detailed, PII-stripped information for a specific order.
- **Inputs**:
  - `order_id` (`StrictInt`, required, `> 0`)
- **Validation boundaries**: Rejects booleans, floats, numeric strings, zero, negative IDs, or missing `order_id`.
- **Output shape**: `Order` model containing `id`, `status`, `currency`, `total`, `date_created`, `date_modified`, `payment_method`, `payment_method_title`, `customer_id`, `line_items`, and computed `line_items_count`.
- **Example Request**: `{"order_id": 101}`
- **Example Response (`structuredContent`)**:
  ```json
  {
    "id": 101,
    "status": "completed",
    "total": "55.00",
    "currency": "USD",
    "customer_id": 12,
    "line_items": [{"product_id": 40, "name": "Mug", "quantity": 1, "total": "20.00"}],
    "line_items_count": 1
  }
  ```
- **Errors**: Returns `isError=True` with `"The requested merchant resource was not found."` on 404.
- **Limitations**: No raw WooCommerce payload access. PII is scrubbed.

## 3. search_products
- **Purpose**: Search and list WooCommerce products with optional text filtering and pagination. *(Note: REST `GET /api/products` preserves its existing `query` query parameter.)*
- **Inputs**:
  - `search` (`StrictStr | None`, optional, trimmed `1..100`)
  - `page` (`StrictInt`, default: `1`, min: `1`)
  - `per_page` (`StrictInt`, default: `10`, min: `1`, max: `50`)
- **Validation boundaries**: Rejects empty/whitespace-only `search` strings, values > 100 chars, booleans/floats for pagination, and `per_page > 50`.
- **Output shape**: `PaginatedResponse[ProductSummary]` (`id`, `name`, `sku`, `price`, `stock_status`, `stock_quantity: int | float | None`, `status`, plus pagination totals).
- **Example Request**: `{"search": "laptop", "page": 1, "per_page": 10}`
- **Example Response (`structuredContent`)**:
  ```json
  {
    "items": [{"id": 202, "name": "Laptop", "sku": "LPT-1", "price": "1200.00", "stock_status": "instock", "stock_quantity": 4, "status": "publish"}],
    "page": 1,
    "per_page": 10,
    "total_items": 1,
    "total_pages": 1
  }
  ```
- **Errors**: Input and upstream/rate-limit errors return `isError=True` with sanitized messages.
- **Limitations**: Paginated catalog read; does not perform an unpaged global store dump.

*(Note: `search_products` searches product catalog entries, whereas `list_orders` filters merchant orders by `status` and `search`.)*

## 4. get_product
- **Purpose**: Get detailed normalized information for a specific product by ID.
- **Inputs**:
  - `product_id` (`StrictInt`, required, `> 0`)
- **Validation boundaries**: Rejects zero, negative IDs, booleans, floats, and numeric strings.
- **Output shape**: `Product` model (`id`, `name`, `sku`, `price`, `regular_price`, `sale_price`, `manage_stock`, `stock_status`, `stock_quantity: int | float | None`, `status`, `date_created`, `date_modified`).
- **Example Request**: `{"product_id": 202}`
- **Example Response (`structuredContent`)**:
  ```json
  {
    "id": 202,
    "name": "Laptop",
    "sku": "LPT-1",
    "price": "1200.00",
    "regular_price": "1299.00",
    "sale_price": "1200.00",
    "manage_stock": true,
    "stock_quantity": 4,
    "stock_status": "instock",
    "status": "publish"
  }
  ```
- **Errors**: Returns `isError=True` with sanitized error text on missing or failing upstream responses.
- **Limitations**: No inventory mutation capabilities.

## 5. low_stock_products
- **Purpose**: Identify managed-stock products whose finite numeric `stock_quantity` is **at or below (`<=`)** the given threshold across a bounded catalog scan.
- **Inputs**:
  - `threshold` (`StrictInt`, default: `5`, min: `0`, max: `100`)
- **Validation boundaries**: Rejects booleans, floats, numeric strings, `< 0`, or `> 100`.
- **Output shape**: `LowStockResponse[ProductSummary]` including `items`, `page`, `per_page`, `total_items`, `total_pages`, `scanned_items`, `scanned_pages`, and `truncated`.
- **Example Request**: `{"threshold": 5}`
- **Example Response (`structuredContent`)**:
  ```json
  {
    "items": [{"id": 303, "name": "Mouse", "sku": "MSE-01", "price": "29.99", "stock_quantity": 2.5, "stock_status": "instock", "status": "publish"}],
    "page": 1,
    "per_page": 50,
    "total_items": 42,
    "total_pages": 1,
    "scanned_items": 42,
    "scanned_pages": 1,
    "truncated": false
  }
  ```
- **Errors**: Validation and upstream failures return `isError=True` with sanitized messages; mid-scan upstream failures fail fast rather than silently returning partial matches.
- **Limitations**: Scans up to 5 pages (`50` items/page = max `250` top-level products per call, setting `truncated=true` when more pages remain); evaluates products with `manage_stock=true` and finite numeric stock (`int`, finite `float`, or valid finite numeric string), excluding `manage_stock=false`, `variation` items, `null`, booleans, `NaN`, and `±Infinity`.
