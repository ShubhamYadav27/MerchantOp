import pytest
from httpx import ASGITransport, AsyncClient
from mcp.server.mcpserver import MCPServer

from app.main import app
from app.mcp.server import mcp_server


def test_mcp_server_initialization() -> None:
    assert isinstance(mcp_server, MCPServer)
    assert mcp_server.name == "MerchantOp"


@pytest.mark.asyncio
async def test_approved_tools_registered() -> None:
    # list_tools() is async in v2.x
    tools = await mcp_server.list_tools()
    tool_names = {t.name for t in tools}

    expected_tools = {
        "list_orders",
        "get_order",
        "search_products",
        "get_product",
        "low_stock_products",
    }

    # Must have exactly 5 tools
    assert tool_names == expected_tools


@pytest.mark.asyncio
async def test_mcp_endpoint_exists() -> None:
    # Test that the /mcp endpoint does not 404
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # GET on streamable http endpoint should return 200 or 400 depending on SDK expectations, but not 404
        response = await client.get("/mcp")
        assert response.status_code != 404


@pytest.mark.asyncio
async def test_health_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
