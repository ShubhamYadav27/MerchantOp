# MerchantOp

Read-only merchant operations through a secure MCP connector.

## Assignment
MerchantOp is a private WooCommerce connector designed for agent-based merchant operations. It is built as a submission for the Razorpay Forward-Deployed Engineer / Agent Studio assignment.

## What it demonstrates
- MCP integration
- Streamable HTTP
- WooCommerce REST API integration
- API-key authentication
- Typed service layer
- Read-only architecture
- Rate limiting
- PII minimization
- Secure credential handling
- Frontend verification UI
- Automated testing

## Architecture

```text
Agent Studio / MCP Client
        ↓
Streamable HTTP
        ↓
MerchantOp MCP Server
        ↓
Service Layer
        ↓
WooCommerce REST API
```

Additionally, a Next.js Verification UI validates the internal read-only API:

```text
Human User
        ↓
Next.js Verification UI
        ↓
Controlled FastAPI API
        ↓
Service Layer
        ↓
WooCommerce REST API
```
**Note:** Browser clients do NOT connect directly to `/mcp`.

## Available MCP Tools
Exactly five tools are exposed to the agent:
1. `list_orders`: Retrieve a paginated list of basic order summaries.
2. `get_order`: Get detailed, PII-sanitized information for a specific order.
3. `search_products`: Search and list WooCommerce products with stock status and pagination.
4. `get_product`: Retrieve detailed price and stock information for a single product.
5. `low_stock_products`: Identify products whose inventory strictly falls below a given threshold.

## Read-only boundary
MerchantOp cannot:
- create, update, cancel, or refund orders
- modify products, inventory, or prices
- delete products
- access WordPress admin
- execute arbitrary WooCommerce endpoints

## Security
- Credentials remain strictly server-side only.
- HTTPS is enforced (with a localhost exception for development).
- The WooCommerce client strictly uses `GET` methods.
- Rate limiting protects upstream limits.
- Input validation protects against unbounded queries.
- Errors are safely sanitized and stack traces are suppressed.
- PII (emails, addresses, phones) is stripped at the Service Layer.
- Arbitrary URLs are strictly prevented.

## Project Structure
- `backend/` - The Python FastAPI application, Service Layer, and MCP Server.
- `frontend/` - Next.js Verification UI.
- `docs/` - Architecture, testing, and security documentation.
- `docker-compose.yml` - Docker setup for orchestration.

## Quick Start

### Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

## Environment Variables
See `.env.example`. Environment configuration happens on the backend:
- `WOOCOMMERCE_STORE_URL`: Base URL of the store (e.g. `https://example.com`)
- `WOOCOMMERCE_CONSUMER_KEY`: API Key (Starts with `ck_`)
- `WOOCOMMERCE_CONSUMER_SECRET`: API Secret (Starts with `cs_`)
- `WOOCOMMERCE_TIMEOUT_SECONDS`: Request timeout bounds
- `WOOCOMMERCE_MAX_RETRIES`: Network resilience bounds
- `MERCHANTOP_RATE_LIMIT_REQUESTS`: Rate limits
- `MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS`: Rate limit window

*NEVER include real credentials in the codebase.*

## Running Tests
Backend:
```bash
pytest -v
ruff check .
black --check .
mypy .
```

Frontend:
```bash
cd frontend
npm run build
npm run lint
npx tsc --noEmit
```

Docker:
```bash
docker compose config
docker compose up --build
```

## Agent Studio Integration
- **MCP Endpoint**: `/mcp`
- **Transport**: Streamable HTTP
- **Authentication**: Native Streamable HTTP session context (Agent Studio configuration must supply appropriate headers if required externally, but the application validates store credentials globally).
- **Tool Discovery**: Tools are natively discoverable using `tools/list`.
- **Capabilities**: Agents can ask to list/search orders and products, and check low stock.
- **Restrictions**: Agents cannot ask MerchantOp to modify inventory, refund orders, fetch customer addresses, or arbitrary store paths.

## Example Agent Requests
- "List the latest orders."
- "Get order 123."
- "Search for products containing 'laptop'."
- "Show products with stock below 10."

## Limitations
- Requires configured WooCommerce API credentials to return real data.
- Contains no real customer data or local sandbox.
- Automated tests rely exclusively on mocked WooCommerce responses.
- Maximum page size is strictly bound to 50 items.
- Rate limiter is currently in-memory/process-local.
- Strictly no mutation support or arbitrary endpoint forwarding.
