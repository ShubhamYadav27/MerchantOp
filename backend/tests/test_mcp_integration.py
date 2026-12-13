from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
import httpx2
import mcp.client.streamable_http as sh
import pytest
import respx
from mcp.client.session import ClientSession
from mcp.types import ToolAnnotations

from app.config import Settings
from app.main import create_app
from app.models.orders import Order, OrderSummary
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary

MCP_PRIMARY_TOKEN = "test-mcp-key"
MCP_HEADERS = {"Authorization": f"Bearer {MCP_PRIMARY_TOKEN}"}
API_HEADERS = {"X-Internal-API-Key": "test-internal-key"}


def _test_settings(**overrides: object) -> Settings:
    base = Settings(
        woocommerce_store_url="https://example.com",
        woocommerce_consumer_key="ck_test",
        woocommerce_consumer_secret="cs_test",
        woocommerce_max_retries=0,
        merchantop_mcp_api_key=MCP_PRIMARY_TOKEN,
        merchantop_mcp_api_key_secondary="",
        merchantop_internal_api_key="test-internal-key",
    )
    return base.model_copy(update=overrides) if overrides else base


@asynccontextmanager
async def open_mcp_session(
    *,
    custom_settings: Settings | None = None,
    headers: dict[str, str] | None = None,
    url: str = "http://127.0.0.1:8000/mcp",
) -> AsyncGenerator[ClientSession, None]:
    fresh_app = create_app(custom_settings or _test_settings())
    req_headers = MCP_HEADERS if headers is None else headers
    async with (
        fresh_app.router.lifespan_context(fresh_app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fresh_app),
            headers=req_headers,
        ) as http_client,
        sh.streamable_http_client(url, http_client=http_client) as streams,
        ClientSession(*streams) as session,
    ):
        await session.initialize()
        yield session


@pytest.mark.asyncio
async def test_mcp_auth_missing_and_invalid_tokens_return_401() -> None:
    fresh_app = create_app(_test_settings())
    async with (
        fresh_app.router.lifespan_context(fresh_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fresh_app),
            base_url="http://127.0.0.1:8000",
        ) as client,
    ):
        for hdrs in ({}, {"Authorization": "Bearer wrong-token"}):
            resp = await client.post("/mcp", headers=hdrs, json={})
            assert resp.status_code == 401
            assert resp.json() == {
                "error": "Unauthorized",
                "code": "UNAUTHORIZED",
            }
            assert resp.headers.get("WWW-Authenticate") == "Bearer"


@pytest.mark.asyncio
async def test_mcp_routing_and_streamable_http_methods() -> None:
    fresh_app = create_app(_test_settings())
    async with (
        fresh_app.router.lifespan_context(fresh_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fresh_app),
            base_url="http://127.0.0.1:8000",
        ) as client,
    ):
        # Legacy /mcp/mcp double mount must return 404
        for method in ("POST", "GET", "DELETE"):
            r_old = await client.request(method, "/mcp/mcp", headers=MCP_HEADERS)
            assert r_old.status_code == 404

        # /health and /ready preserved without MCP auth
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}

        r_ready = await client.get("/ready")
        assert r_ready.status_code == 200
        assert r_ready.json() == {"status": "ready", "reason": None}

        # /api/* internal key protection preserved
        r_api_unauth = await client.get("/api/orders")
        assert r_api_unauth.status_code == 401

        # Streamable HTTP initialize + GET + DELETE with valid session ID
        init_resp = await client.post(
            "/mcp",
            headers={
                **MCP_HEADERS,
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
        )
        assert init_resp.status_code == 200
        session_id = init_resp.headers.get("Mcp-Session-Id")
        assert session_id

        # GET /mcp without session id is rejected by SDK (400), not 404/405
        get_no_sess = await client.get("/mcp", headers=MCP_HEADERS)
        assert get_no_sess.status_code == 400

        # DELETE /mcp terminates the created session cleanly
        del_resp = await client.delete(
            "/mcp",
            headers={**MCP_HEADERS, "Mcp-Session-Id": session_id},
        )
        assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_mcp_transport_security_hosts_and_origins() -> None:
    custom = _test_settings(
        merchantop_mcp_allowed_hosts="127.0.0.1:*,localhost:*,[::1]:*,mcp.merchant.example",
        merchantop_mcp_allowed_origins="http://127.0.0.1:*,http://localhost:*,https://studio.merchant.example",
    )
    fresh_app = create_app(custom)
    async with (
        fresh_app.router.lifespan_context(fresh_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fresh_app),
            base_url="http://127.0.0.1:8000",
        ) as client,
    ):
        for allowed_url in (
            "http://127.0.0.1:8000/mcp",
            "http://localhost:8000/mcp",
            "http://[::1]:8000/mcp",
        ):
            r_ok_host = await client.get(allowed_url, headers=MCP_HEADERS)
            assert r_ok_host.status_code != 421

        # Unexpected host rejected (421 Misdirected Request)
        r_bad_host = await client.post(
            "http://evil.example:8000/mcp",
            headers=MCP_HEADERS,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert r_bad_host.status_code == 421

        # Configured origin allowed vs unexpected origin rejected (403)
        r_ok_origin = await client.post(
            "http://localhost:8000/mcp",
            headers={
                **MCP_HEADERS,
                "Origin": "https://studio.merchant.example",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert r_ok_origin.status_code != 403

        r_bad_origin = await client.post(
            "http://localhost:8000/mcp",
            headers={**MCP_HEADERS, "Origin": "https://attacker.example"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert r_bad_origin.status_code == 403


@pytest.mark.asyncio
async def test_tool_discovery_schemas_and_annotations() -> None:
    async with open_mcp_session() as session:
        tools_result = await session.list_tools()

    assert len(tools_result.tools) == 5
    tools_by_name = {t.name: t for t in tools_result.tools}
    assert set(tools_by_name.keys()) == {
        "list_orders",
        "get_order",
        "search_products",
        "get_product",
        "low_stock_products",
    }

    expected_annotations = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    )
    for tool in tools_result.tools:
        assert tool.description
        assert tool.annotations == expected_annotations
        assert tool.output_schema is not None
        assert tool.output_schema.get("type") == "object"

    list_orders_props = tools_by_name["list_orders"].input_schema["properties"]
    assert set(list_orders_props.keys()) == {"page", "per_page", "status", "search"}
    assert "search_query" not in list_orders_props

    search_products_props = tools_by_name["search_products"].input_schema["properties"]
    assert set(search_products_props.keys()) == {"search", "page", "per_page"}
    assert "query" not in search_products_props

    assert set(tools_by_name["get_order"].input_schema["properties"].keys()) == {
        "order_id"
    }
    assert set(tools_by_name["get_product"].input_schema["properties"].keys()) == {
        "product_id"
    }
    assert set(
        tools_by_name["low_stock_products"].input_schema["properties"].keys()
    ) == {"threshold"}


@pytest.mark.asyncio
@respx.mock
async def test_end_to_end_tools_return_validated_structured_outputs() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(
        json=[
            {
                "id": 100,
                "status": "completed",
                "total": "50.00",
                "currency": "USD",
                "line_items": [{"quantity": 2}],
            }
        ],
        headers={"X-WP-Total": "1", "X-WP-TotalPages": "1"},
    )
    respx.get("https://example.com/wp-json/wc/v3/orders/100").respond(
        json={
            "id": 100,
            "status": "completed",
            "total": "50.00",
            "currency": "USD",
            "customer_id": 1,
            "line_items": [
                {"product_id": 200, "name": "Mug", "quantity": 2, "total": "50.00"}
            ],
        }
    )
    respx.get("https://example.com/wp-json/wc/v3/products").respond(
        json=[
            {
                "id": 200,
                "name": "Test Product",
                "sku": "TP-200",
                "price": "25.00",
                "manage_stock": True,
                "stock_status": "instock",
                "stock_quantity": 2.5,
                "status": "publish",
            }
        ],
        headers={"X-WP-Total": "1", "X-WP-TotalPages": "1"},
    )
    respx.get("https://example.com/wp-json/wc/v3/products/200").respond(
        json={
            "id": 200,
            "name": "Test Product",
            "sku": "TP-200",
            "price": "25.00",
            "regular_price": "30.00",
            "sale_price": "25.00",
            "manage_stock": True,
            "stock_status": "instock",
            "stock_quantity": 2.5,
            "status": "publish",
        }
    )

    async with open_mcp_session() as session:
        orders_res = await session.call_tool(
            "list_orders", {"page": 1, "per_page": 10, "status": "completed"}
        )
        assert orders_res.is_error is False
        assert orders_res.structured_content is not None
        parsed_orders = PaginatedResponse[OrderSummary].model_validate(
            orders_res.structured_content
        )
        assert parsed_orders.items[0].id == 100
        assert parsed_orders.items[0].line_items_count == 2

        order_res = await session.call_tool("get_order", {"order_id": 100})
        assert order_res.is_error is False
        assert order_res.structured_content is not None
        parsed_order = Order.model_validate(order_res.structured_content)
        assert parsed_order.id == 100
        assert parsed_order.line_items_count == 2

        search_res = await session.call_tool(
            "search_products", {"search": "Test", "page": 1, "per_page": 10}
        )
        assert search_res.is_error is False
        assert search_res.structured_content is not None
        parsed_search = PaginatedResponse[ProductSummary].model_validate(
            search_res.structured_content
        )
        assert parsed_search.items[0].name == "Test Product"

        product_res = await session.call_tool("get_product", {"product_id": 200})
        assert product_res.is_error is False
        assert product_res.structured_content is not None
        parsed_product = Product.model_validate(product_res.structured_content)
        assert parsed_product.id == 200
        assert parsed_product.stock_quantity == 2.5

        low_stock_res = await session.call_tool("low_stock_products", {"threshold": 5})
        assert low_stock_res.is_error is False
        assert low_stock_res.structured_content is not None
        parsed_low_stock = LowStockResponse[ProductSummary].model_validate(
            low_stock_res.structured_content
        )
        assert parsed_low_stock.items[0].stock_quantity == 2.5
        assert parsed_low_stock.scanned_pages == 1
        assert parsed_low_stock.truncated is False


@pytest.mark.asyncio
@respx.mock
async def test_mcp_error_paths_return_is_error_true_and_sanitized_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings as global_settings

    monkeypatch.setattr(global_settings, "woocommerce_max_retries", 0)
    respx.get("https://example.com/wp-json/wc/v3/orders/999").respond(status_code=404)
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(
        status_code=401, json={"message": "Bad key ck_secret_leak"}
    )
    respx.get("https://example.com/wp-json/wc/v3/products/1").respond(status_code=403)
    respx.get("https://example.com/wp-json/wc/v3/products").mock(
        side_effect=[
            httpx.Response(429),
            httpx.TimeoutException("timed out at https://example.com"),
            httpx.Response(200, content=b"<html>not json</html>"),
        ]
    )

    async with open_mcp_session() as session:
        # Invalid tool input -> isError=True
        for tool_name, bad_args in (
            ("list_orders", {"page": -1}),
            ("list_orders", {"search": "   "}),
            ("list_orders", {"status": "INVALID!"}),
            ("get_order", {"order_id": True}),
            ("get_order", {"order_id": "100"}),
            ("search_products", {"search": ""}),
            ("get_product", {"product_id": 0}),
            ("low_stock_products", {"threshold": 1.5}),
            ("low_stock_products", {"threshold": 101}),
        ):
            bad_res = await session.call_tool(tool_name, bad_args)
            assert bad_res.is_error is True

        # Upstream failures -> isError=True with sanitized messages
        r_404 = await session.call_tool("get_order", {"order_id": 999})
        assert r_404.is_error is True
        assert "not found" in getattr(r_404.content[0], "text", "").lower()

        r_401 = await session.call_tool("list_orders", {"page": 1, "per_page": 10})
        assert r_401.is_error is True
        text_401 = getattr(r_401.content[0], "text", "").lower()
        assert "authentication failed" in text_401
        assert "ck_secret_leak" not in text_401
        assert "ck_test" not in text_401

        r_403 = await session.call_tool("get_product", {"product_id": 1})
        assert r_403.is_error is True
        assert "forbidden" in getattr(r_403.content[0], "text", "").lower()

        r_429 = await session.call_tool("search_products", {"search": "mug"})
        assert r_429.is_error is True
        assert "rate limit" in getattr(r_429.content[0], "text", "").lower()

        r_timeout = await session.call_tool("search_products", {"search": "mug"})
        assert r_timeout.is_error is True
        text_timeout = getattr(r_timeout.content[0], "text", "").lower()
        assert "timed out" in text_timeout
        assert "example.com" not in text_timeout

        r_invalid = await session.call_tool("search_products", {"search": "mug"})
        assert r_invalid.is_error is True
        text_invalid = getattr(r_invalid.content[0], "text", "").lower()
        assert "invalid response" in text_invalid
        assert "<html>" not in text_invalid


@pytest.mark.asyncio
async def test_mcp_secondary_key_rotation_and_revocation() -> None:
    rotated_settings = _test_settings(
        merchantop_mcp_api_key="primary-key-v1",
        merchantop_mcp_api_key_secondary="secondary-key-v2",
    )
    sec_headers = {"Authorization": "Bearer secondary-key-v2"}

    async with open_mcp_session(
        custom_settings=rotated_settings, headers=sec_headers
    ) as session:
        tools = await session.list_tools()
        assert len(tools.tools) == 5

    # Revoke secondary key -> must immediately reject with 401
    revoked_settings = _test_settings(
        merchantop_mcp_api_key="primary-key-v1",
        merchantop_mcp_api_key_secondary="",
    )
    revoked_app = create_app(revoked_settings)
    async with (
        revoked_app.router.lifespan_context(revoked_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=revoked_app),
            base_url="http://127.0.0.1:8000",
        ) as raw_client,
    ):
        revoked = await raw_client.post("/mcp", headers=sec_headers)
        assert revoked.status_code == 401
        assert revoked.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}
