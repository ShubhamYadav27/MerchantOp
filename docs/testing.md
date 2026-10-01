# Testing and Verification Strategy

The MerchantOp MCP Connector implements a comprehensive, multi-layered testing strategy to guarantee security, stability, and correctness without modifying production WooCommerce data.

## Test Architecture

Our test suite is divided into several strict layers:
1. **Unit Tests**: Fast, isolated tests for Domain Models, Service Layer, Validation boundaries, and Rate Limiting logic.
2. **Integration Tests**: Tests mapping `OrderService` and `ProductService` directly to the `WooCommerceClient`.
3. **MCP Streamable HTTP Tests**: End-to-end verifications invoking `POST /mcp` through a real asynchronous ASGI test client using `mcp.client.streamable_http`.
4. **Frontend API Tests**: Tests verifying the explicit `/api/*` controlled REST endpoints mounted strictly for the read-only verification UI.
5. **Static Verification**: `npm run build`, `tsc`, and `eslint` for the Next.js frontend to ensure type safety and production readiness.

## Mocking Strategy

**No real external API calls are made during tests.**
We use `respx` to safely intercept and mock all outgoing HTTP traffic to `https://example.com/wp-json/wc/v3/*`.
This guarantees that tests are deterministic, offline, and completely safe from accidental mutations to a real store.

## Running the Tests

### Backend Testing (Python)
Navigate to the `backend` directory, activate your virtual environment, and run:
```bash
pytest
```
This single command runs all unit, integration, MCP, and frontend-API tests seamlessly (currently 63 tests).

For static analysis and formatting checks:
```bash
ruff check .
black --check .
mypy .
```

### Frontend Testing (Next.js)
Navigate to the `frontend` directory and run:
```bash
npm run build
npm run lint
npx tsc --noEmit
```

## Security Audits

As part of the CI/CD requirements, the project has undergone strict verification:
- **No Browser Credentials**: Verified that no `NEXT_PUBLIC_` env vars expose WooCommerce keys.
- **Data Minimization (PII)**: Verified that output models drop all emails, phone numbers, and full addresses.
- **Mutation Safety**: Verified that the `WooCommerceClient` actively refuses any HTTP verb other than `GET`.
- **Arbitrary Request Safety**: Verified that the API does not expose any generic proxy endpoint.

## Known Limitations
- Tests currently do not run against a live WooCommerce sandbox instance.
- Frontend testing is limited to static analysis and backend-API response structures; no end-to-end browser automation (e.g. Playwright) is currently implemented.
