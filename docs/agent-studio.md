# MCP Client & Agent Studio Integration

MerchantOp acts as a strictly controlled read-only WooCommerce connector for MCP-compatible clients, including Agent Studio and custom `mcp` SDK clients.

## Connectivity (Implemented Through Phase 5A)

- **Canonical MCP Endpoint:** `/mcp` (`POST`, `GET`, `DELETE`; legacy `/mcp/mcp` double mount has been removed and returns `404`).
- **Transport:** Streamable HTTP (`mcp>=2.2.0`; no legacy `/sse` or WebSocket endpoints).
- **MCP Client Authentication (Fail-Closed):** Clients must supply `Authorization: Bearer <MERCHANTOP_MCP_API_KEY>` (with optional `MERCHANTOP_MCP_API_KEY_SECONDARY` supported for zero-downtime key rotation). Missing or invalid tokens receive HTTP `401 Unauthorized` before reaching the MCP session manager.
- **Transport Security (DNS Rebinding Protection):** Incoming `Host` and `Origin` headers are validated against `MERCHANTOP_MCP_ALLOWED_HOSTS` (local dev default `127.0.0.1:*,localhost:*,[::1]:*`) and `MERCHANTOP_MCP_ALLOWED_ORIGINS` (local dev default `http://127.0.0.1:*,http://localhost:*,http://[::1]:*`). Production deployments must configure explicit domain hosts/origins (wildcards are rejected).
- **WooCommerce Credentials:** Managed strictly server-side via environment variables or `*_FILE` secret paths (`WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`), never sent to Agent Studio or browser clients.

## Available Capabilities

Exactly five read-only tools are registered with `ToolAnnotations(readOnlyHint=true, destructiveHint=false, idempotentHint=true, openWorldHint=true)`, typed `outputSchema` structured responses, and `ToolError` (`isError=true`) error reporting:

1. `list_orders` — paginated, PII-stripped order summaries (`page`, `per_page`, `status`, `search`).
2. `get_order` — normalized order detail and line items (`order_id`).
3. `search_products` — paginated product catalog search/listing (`search`, `page`, `per_page`).
4. `get_product` — normalized product detail and stock fields (`product_id`).
5. `low_stock_products` — bounded 5-page / 250-item scan for managed products at or below `threshold` (`0..100`, default `5`), supporting finite numeric stock quantities.

### What the Agent Can Do
- Read recent orders via pagination (`max 50/page`), optional `status`, and `search`.
- Retrieve normalized details for a specific order ID.
- Search or browse the product catalog.
- Retrieve pricing and stock inventory (`int | float | None`) for a specific product ID.
- Identify low-stock products at or below an inclusive threshold (`0..100`), with explicit scan and truncation metadata.

### What the Agent Cannot Do
The Agent is architecturally prevented from:
- Modifying merchant state (creating, editing, cancelling, or deleting orders/products/inventory).
- Accessing arbitrary WooCommerce REST paths (e.g. `/wp-json/wc/v3/customers`).
- Retrieving secrets, headers, system metadata, or webhook configurations.
- Performing WordPress administrative operations.
- Extracting raw customer emails, phone numbers, billing addresses, or shipping addresses.

## Roadmap Distinction
- **Implemented (Phases 2A–4 & 5A):** Canonical `/mcp` Streamable HTTP routing, Bearer auth + rotation, host/origin transport security, rate limiting, correlation logging, bounded WooCommerce `GET` retries, structured MCP outputs, `ToolError` semantics, dashboard cookie auth + diagnostics, and offline live-test isolation. *(Live WooCommerce staging integration remains **NOT VERIFIED** without real merchant credentials.)*
- **Planned (Not Started):** Phase 5B (authorized live WooCommerce staging verification), Phase 6 (Agent Skill packaging), and Phase 7 (hardened Dockerfiles, Compose wiring, and CI).
