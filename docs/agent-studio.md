# Agent Studio Integration

MerchantOp acts as a strictly controlled bridge designed precisely for a safe read-only experience inside an Agent Studio environment.

## Connectivity

- **MCP Endpoint**: `/mcp`
- **Transport**: Streamable HTTP
- **Authentication**: Authentication strictly applies to the WooCommerce store connection (managed natively via local backend environment variables `WOOCOMMERCE_CONSUMER_KEY`, etc.). The Agent Studio configuration relies on the native Streamable HTTP protocol context to invoke the underlying REST tools securely.

## Available Capabilities

Exactly five tools are exported to the Agent:
1. `list_orders`
2. `get_order`
3. `search_products`
4. `get_product`
5. `low_stock_products`

### What the Agent Can Do
The Agent can:
- Read recent orders via pagination.
- Retrieve granular details for a specific order by ID.
- Search the product catalog.
- Retrieve price points and stock inventory for a specific product.
- Proactively identify low-stock products based on a numeric threshold.

### What the Agent Cannot Do
The Agent is architecturally prevented from:
- Modifying merchant state (creating, editing, or deleting orders/products).
- Accessing arbitrary WooCommerce REST paths (e.g. `/wp-json/wc/v3/customers`).
- Retrieving secrets, system metadata, or webhook configurations.
- Performing WordPress administrative operations.
- Extracting raw customer addresses, emails, or phone numbers.

*(Note: We do not document external Agent Studio UI configurations here since the system relies natively on discovering tools directly over the `/mcp` endpoint and validating the payloads via FastAPI).*
