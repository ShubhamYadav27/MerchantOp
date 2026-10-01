# Architecture

The MerchantOp MCP Connector is designed as a secure, read-only gateway between an Agent/MCP Client and a WooCommerce store.

## Approved Future Architecture

```mermaid
flowchart TD
    Agent[Agent / MCP Client]
    Server[MerchantOp MCP Server]
    Registry[Tool Registry]
    Service[Service Layer]
    Client[WooCommerce Client]
    WooCommerce[WooCommerce REST API]
    Frontend[Next.js Demonstration UI]

    Agent -- "Streamable HTTP (MCP)" --> Server
    Server --> Registry
    Registry --> Service
    Service --> Client
    Client -- "HTTPS (Read-only)" --> WooCommerce
    Frontend -- "Internal API" --> Server
```

## Architecture Principles

- **Transport Protocol**: The MCP transport is Streamable HTTP. Legacy SSE is NOT the primary transport.
- **Frontend Role**: Next.js serves purely as a demonstration UI and verification layer, not the primary client.
- **Credential Security**: All WooCommerce credentials remain server-side in the environment (e.g., `.env`). They are never exposed to the agent or frontend.
- **Controlled Access**: The connector is strictly read-only. It exposes specific business-level tools (e.g., list_orders, search_products) and does not proxy raw requests.
- **No Arbitrary Forwarding**: Arbitrary endpoint forwarding is prohibited. The service layer restricts outbound requests to explicitly allowlisted paths.
- **Data Minimization (PII)**: The Service Layer enforces strict domain models (`Order`, `Product`) that drop all non-essential and personally identifiable information (PII) before returning it up to the Tool Registry.

*Note: The system is now fully complete through Phase 7.*
## Phase 5 Security and Safety Updates

Phase 5 introduced an application-level Rate Limiting Middleware layer positioned directly in front of the Tool Registry to throttle abusive API usage before it reaches domain services. 

Data minimization was solidified:
- **Input safety**: Bounding text searches to reasonable string lengths and enforcing max pagination bounds (e.g. le=50).
- **SSRF protection**: Base URL paths are restricted entirely to configured variables (settings.normalized_store_url). Arbitrary URLs and scheme tampering are caught.
- **Logging Safety**: Structured JSON logging only traces HTTP verb, status code, and timing metrics on the MCP edge. Tool arguments, payload bodies, headers, and authentication logic are actively withheld from STDOUT.
