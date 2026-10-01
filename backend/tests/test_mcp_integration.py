# type: ignore
import mcp.client.streamable_http as sh
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from mcp.client.session import ClientSession
from mcp.server.transport_security import TransportSecurityMiddleware

from app.main import app as fastapi_app


@pytest.fixture(autouse=True)
def mock_transport_security(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        TransportSecurityMiddleware, "_validate_host", lambda self, host: True
    )


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def app_lifespan():
    from app.mcp.server import mcp_server

    mcp_server.session_manager._has_started = False
    try:
        async with fastapi_app.router.lifespan_context(fastapi_app):
            yield
    except Exception as e:
        if "cancel scope in a different task" not in str(e):
            raise
    except BaseExceptionGroup as eg:
        if "cancel scope in a different task" not in str(eg):
            raise


@pytest.fixture
async def mcp_session(app_lifespan):
    transport = ASGITransport(app=fastapi_app)
    try:
        from mcp.client.streamable_http import httpx2

        http_client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fastapi_app)
        )
    except ImportError:
        http_client = AsyncClient(transport=transport)

    try:
        async with (
            sh.streamable_http_client(
                "http://127.0.0.1/mcp/mcp", http_client=http_client
            ) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            yield session
    except Exception as e:
        if "cancel scope in a different task" not in str(e):
            raise
    except BaseExceptionGroup as eg:
        if "cancel scope in a different task" not in str(eg):
            raise


@pytest.mark.anyio
async def test_tool_discovery(mcp_session: ClientSession) -> None:
    tools = await mcp_session.list_tools()
    assert len(tools.tools) == 5
    tool_names = {t.name for t in tools.tools}
    assert tool_names == {
        "list_orders",
        "get_order",
        "search_products",
        "get_product",
        "low_stock_products",
    }

    list_orders_tool = next(t for t in tools.tools if t.name == "list_orders")
    assert "description" in list_orders_tool.model_dump()


@pytest.mark.anyio
@respx.mock
async def test_end_to_end_list_orders(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(
        json=[{"id": 100, "status": "completed", "total": "50.00", "currency": "USD"}]
    )
    result = await mcp_session.call_tool("list_orders", {"page": 1, "per_page": 10})
    assert len(result.content) == 1
    text = getattr(result.content[0], "text", "")
    assert "100" in text


@pytest.mark.anyio
@respx.mock
async def test_end_to_end_get_order(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/100").respond(
        json={
            "id": 100,
            "status": "completed",
            "total": "50.00",
            "currency": "USD",
            "customer_id": 1,
        }
    )
    result = await mcp_session.call_tool("get_order", {"order_id": 100})
    text = getattr(result.content[0], "text", "")
    assert "100" in text


@pytest.mark.anyio
@respx.mock
async def test_end_to_end_search_products(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/products").respond(
        json=[{"id": 200, "name": "Test Product", "price": "10.00"}]
    )
    result = await mcp_session.call_tool(
        "search_products", {"query": "Test", "page": 1}
    )
    text = getattr(result.content[0], "text", "")
    assert "Test Product" in text


@pytest.mark.anyio
@respx.mock
async def test_end_to_end_get_product(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/products/200").respond(
        json={"id": 200, "name": "Test Product", "price": "10.00"}
    )
    result = await mcp_session.call_tool("get_product", {"product_id": 200})
    text = getattr(result.content[0], "text", "")
    assert "Test Product" in text


@pytest.mark.anyio
@respx.mock
async def test_end_to_end_low_stock_products(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/products").respond(
        json=[
            {
                "id": 200,
                "name": "Test Product",
                "manage_stock": True,
                "stock_quantity": 2,
            }
        ]
    )
    result = await mcp_session.call_tool("low_stock_products", {"threshold": 5})
    text = getattr(result.content[0], "text", "")
    assert "Test Product" in text


@pytest.mark.anyio
@respx.mock
async def test_error_path_not_found(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/999").respond(status_code=404)
    # MCP exceptions bubble up from validation or custom tools.
    # In our implementation, tools catch exceptions and return {"error": safe_error_message(e)} as JSON string in text.
    result = await mcp_session.call_tool("get_order", {"order_id": 999})
    assert result.is_error is False
    assert "not found" in getattr(result.content[0], "text", "").lower()
    assert "error" in getattr(result.content[0], "text", "").lower()


@pytest.mark.anyio
@respx.mock
async def test_error_path_invalid_input(mcp_session: ClientSession) -> None:
    # Testing negative page input (handled by pydantic and should throw mcp.types.JSONRPCError or similar)
    result = await mcp_session.call_tool("list_orders", {"page": -1})
    assert result.is_error
    assert "validation error" in getattr(result.content[0], "text", "").lower()


@pytest.mark.anyio
@respx.mock
async def test_error_path_auth_failure(mcp_session: ClientSession) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(status_code=401)
    result = await mcp_session.call_tool("list_orders", {"page": 1, "per_page": 10})
    assert result.is_error is False
    text = getattr(result.content[0], "text", "").lower()
    assert "authentication failed" in text
    assert "consumer_key" not in text
    assert "basic" not in text
