# MerchantOp Frontend Architecture

## Purpose
The MerchantOp Frontend is a human-facing DEMO and VERIFICATION UI built with Next.js 15 (App Router), React, and Tailwind CSS. 
Its sole purpose is to demonstrate and verify the read-only functionality provided by the MerchantOp backend without requiring an MCP client.

## Security Model
To maintain strict isolation and security:
1. **No Direct MCP Connection**: The browser never connects directly to the `/mcp` endpoint (which is reserved for Agent Studio/MCP clients).
2. **Server-Side API Layer**: The Next.js frontend calls dedicated `GET /api/*` endpoints on the MerchantOp backend. These endpoints reuse the exact same safe Service Layer (`OrderService`, `ProductService`) as the MCP tools.
3. **No Credential Exposure**: WooCommerce credentials are NEVER exposed to the frontend. They remain strictly in the backend's `.env` configuration.
4. **No Write Operations**: The UI does not provide and the backend does not expose any mutation endpoints (e.g., updating stock, changing order status). All interactions are strictly read-only.
5. **PII Sanitization**: Customer Personally Identifiable Information (PII) is stripped at the backend service layer before the data ever reaches the frontend.

## Available UI Functionality
- **Dashboard (`/`)**: High-level overview of connection status to WooCommerce and the MCP server, showing a snapshot of recent orders.
- **Orders List (`/orders`)**: Paginated view of normalized WooCommerce orders.
- **Order Detail (`/orders/[id]`)**: Granular look at order metadata and line items (PII sanitized).
- **Products List (`/products`)**: Paginated and searchable view of WooCommerce products, including stock status.
- **Low Stock Intelligence (`/products/low-stock`)**: A specialized view indicating which products fall strictly below a user-defined threshold, providing read-only inventory context.
- **MCP Tools Directory (`/mcp-tools`)**: Reference list mapping out the 5 approved MCP tools, their inputs, and capabilities.
- **Security & Connection Status (`/security`)**: Verification panel confirming the architectural enforcements (e.g. Streamable HTTP, no arbitrary URLs).

## Technical Implementation
- **Next.js App Router**: Utilizes `page.tsx` boundaries to handle explicit routes without heavy client-side state.
- **Server Components**: All fetches happen implicitly on the Node.js backend. Client-side Javascript does not hold WooCommerce state.
- **Error/Loading States**: Native error bubbling catches empty datasets, failed backend connections, and 404 thresholds gracefully, showing red UI banners rather than crashing the browser.

## Limitations
- **Read-Only**: No capabilities exist to modify orders, products, or customers.
- **No LLM Integration**: The frontend does not include a chat interface or LLM orchestration. That is handled by Agent Studio.
- **No Generic Proxying**: The backend explicitly models endpoints like `/api/orders`; it does not blindly forward frontend fetch requests to WooCommerce.

## Local Startup Instructions

1. Start the backend:
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # or .\.venv\Scripts\activate on Windows
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

2. Start the frontend:
```bash
cd frontend
npm install
npm run dev
```

3. View the Demo UI:
Navigate to `http://localhost:3000` in your browser.
