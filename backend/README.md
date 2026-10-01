
## Phase 4 implementation

Phase 4 exposes the MerchantOp service capabilities through the official MCP Python SDK using Streamable HTTP.

### MCP Layer
The MCP server uses the `MCPServer` primitive (from `mcp>=2.x`). It mounts natively into the FastAPI application under the `/mcp` route.

### Tool Constraints
Exactly five explicit tools are provided to the agent:
- `list_orders`
- `get_order`
- `search_products`
- `get_product`
- `low_stock_products`

No arbitrary HTTP requests or arbitrary endpoints are permitted. The agent cannot modify state (no POST, PUT, DELETE).

### Error Sanitization
Internal service exceptions are cleanly caught and mapped to safe, generic strings (e.g. `Merchant API authentication failed`) preventing credentials, upstream URLs, or stack traces from reaching the agent.
## Phase 5 implementation

Phase 5 hardens the MerchantOp MCP Server against abuse and restricts unauthorized API usage.

### Read-only Enforcement
The WooCommerce Client strictly accepts GET requests. Arbitrary proxy routes are prohibited, and arbitrary user-provided paths/hosts trigger ValueError validations before HTTP transmission.

### Rate Limiting
A memory-based rate limiter algorithm (configurable via MERCHANTOP_RATE_LIMIT_REQUESTS and MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS) intercepts the FastAPI lifecycle at /mcp. It returns a deterministic 429 JSON response before hitting expensive or side-effect heavy logic. The health endpoint is intentionally excluded.

### Security and Input Validation
- Tool Inputs: Strict Field configurations prevent unbounded pagination, enforce minimum/maximum values, and bound free-text searches to 100 characters to mitigate ReDoS and query flooding.
- Credentials: API consumer keys and secrets remain mathematically injected. Errors mask implementation details into safe string outputs. 
- Structured Logging: Minimal, sanitized request tracing is implemented. It deliberately excludes headers, bodies, or PII.

