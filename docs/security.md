# Security

The MerchantOp MCP Connector implements defense-in-depth methodologies focusing on data minimization, authentication safety, and resource bounding.

## Actually Implemented Controls

1. **Server-Side Credentials**: WooCommerce consumer keys and secrets are processed entirely in memory by the backend service. They are never transmitted over the `/mcp` protocol, never exposed to the frontend, and explicitly blocked from exception stack traces.
2. **HTTPS Enforcement**: The `WooCommerceClient` guarantees `https://` is used (with an explicit fallback permitted *only* for `localhost` and `127.0.0.1` environments).
3. **GET-Only Client**: The upstream API client explicitly checks `if method.upper() != "GET"` and raises a hard fault, categorically preventing `POST`, `PUT`, `DELETE`, and `PATCH`.
4. **Arbitrary URL Prevention**: `WooCommerceClient` statically prefixes the pre-configured base URL and rejects any relative paths beginning with `http`.
5. **Strict Integer Validation**: Pydantic models leverage `StrictInt` or integer assertions, guaranteeing parameter boundaries (e.g. `order_id > 0`).
6. **Pagination Limits**: `per_page` variables are globally restricted to `le=50` to prevent Denial of Wallet/DDoS attacks on the WooCommerce API.
7. **Search Length Limits**: Text-based inputs (`search`, `query`) are statically bound via Pydantic `MaxLength(100)` constraints.
8. **Threshold Limits**: The `low_stock_products` threshold is constrained (`le=100`) to bound downstream batch calculations.
9. **Rate Limiting**: An ASGI-level rate-limiting middleware governs incoming MCP payload traffic, halting abusive automated bursts before they touch domain logic.
10. **Safe Error Sanitization**: Non-success HTTP errors (401, 403, 404, 5xx) are uniformly caught and raised as custom typed Exceptions (e.g. `AuthenticationError`), which are serialized to standard string formats by MCP rather than bleeding raw HTML/JSON tracebacks to the client.
11. **PII Minimization**: The Domain models explicitly use `ConfigDict(extra="ignore")` to silently discard all untyped data returned by WooCommerce. No email, phone, billing address, or shipping address structures exist in the typings.
12. **Logging Restrictions**: Application logs capture structured `method` and `status_code` metadata but explicitly avoid logging Request bodies or `headers` where secrets live.
