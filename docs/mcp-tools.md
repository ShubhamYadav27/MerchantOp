# MCP Tool Documentation

The MerchantOp MCP Server exports exactly five read-only tools to the Agent Studio. 

## 1. list_orders
- **Purpose**: Retrieve a paginated list of basic order summaries.
- **Inputs**: 
  - `page` (int, default: 1, min: 1)
  - `per_page` (int, default: 10, max: 50)
  - `status` (str, optional)
  - `search` (str, optional)
- **Validation boundaries**: Rejects pages < 1 and per_page > 50.
- **Output shape**: A `PaginatedResponse[OrderSummary]` containing ID, status, currency, total, date_created, and line_items_count.
- **Example Request**: `{"page": 1, "per_page": 5, "status": "completed"}`
- **Example Response**: 
  ```json
  {
    "items": [{"id": 101, "status": "completed", "total": "55.00", "currency": "USD", "line_items_count": 2}],
    "page": 1,
    "per_page": 5
  }
  ```
- **Errors**: `validation error` on bad input types.
- **Limitations**: Strips all customer identities and billing details.

## 2. get_order
- **Purpose**: Retrieve detailed information for a specific order.
- **Inputs**:
  - `order_id` (int, min: 1)
- **Validation boundaries**: Rejects non-integer or zero IDs.
- **Output shape**: An `Order` model containing detailed line items, payment method titles, and metadata.
- **Example Request**: `{"order_id": 101}`
- **Example Response**:
  ```json
  {
    "id": 101,
    "status": "completed",
    "total": "55.00",
    "currency": "USD",
    "customer_id": 12,
    "line_items": [{"product_id": 40, "name": "Mug", "quantity": 1, "total": "20.00"}]
  }
  ```
- **Errors**: Safely sanitized `The requested resource was not found on WooCommerce.` on 404.
- **Limitations**: No raw payload access. PII is scrubbed.

## 3. search_products
- **Purpose**: Search and list WooCommerce products with pagination.
- **Inputs**:
  - `query` (str, optional, max length: 100)
  - `page` (int, default: 1, min: 1)
  - `per_page` (int, default: 10, max: 50)
- **Validation boundaries**: Protects against unbound regex or massive string queries.
- **Output shape**: A `PaginatedResponse[ProductSummary]` with basic catalog intelligence.
- **Example Request**: `{"query": "laptop", "page": 1, "per_page": 10}`
- **Example Response**:
  ```json
  {
    "items": [{"id": 202, "name": "Laptop", "sku": "LPT-1", "price": "1200.00", "stock_status": "instock"}],
    "page": 1,
    "per_page": 10
  }
  ```
- **Errors**: Rate limit boundaries apply.
- **Limitations**: Not a real-time global export. 

*(Note: `search_products` fundamentally differs from `list_orders` search/filter behavior as it provides keyword matching explicitly against product titles and SKUs.)*

## 4. get_product
- **Purpose**: Get detailed information for a specific product by ID.
- **Inputs**:
  - `product_id` (int, min: 1)
- **Validation boundaries**: Rejects zero/negative IDs.
- **Output shape**: A `Product` model with explicit stock tracking data.
- **Example Request**: `{"product_id": 202}`
- **Example Response**:
  ```json
  {
    "id": 202,
    "name": "Laptop",
    "price": "1200.00",
    "manage_stock": true,
    "stock_quantity": 4,
    "stock_status": "instock"
  }
  ```
- **Errors**: Safely sanitizes missing resource scenarios.
- **Limitations**: No inventory mutation capabilities.

## 5. low_stock_products
- **Purpose**: Identify products whose stock quantity is strictly below a given threshold.
- **Inputs**:
  - `threshold` (int, default: 5, min: 1, max: 100)
- **Validation boundaries**: Prevents massive thresholds > 100.
- **Output shape**: A `PaginatedResponse[ProductSummary]` focusing purely on un-replenished inventory.
- **Example Request**: `{"threshold": 3}`
- **Example Response**:
  ```json
  {
    "items": [{"id": 303, "name": "Mouse", "stock_quantity": 2, "stock_status": "instock"}],
    "page": 1,
    "per_page": 50
  }
  ```
- **Errors**: Invalid payload shapes raise `validation error`.
- **Limitations**: Only processes products explicitly configured with `manage_stock=true`. Unmanaged products are excluded.
