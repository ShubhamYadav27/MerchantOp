import pytest
from httpx import ASGITransport, AsyncClient
from mcp.server.mcpserver import MCPServer

from app.main import app, create_app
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
async def test_mcp_endpoint_exists_and_double_mount_removed() -> None:
    fresh_app = create_app()
    async with (
        fresh_app.router.lifespan_context(fresh_app),
        AsyncClient(
            transport=ASGITransport(app=fresh_app),
            base_url="http://127.0.0.1:8000",
        ) as client,
    ):
        response = await client.get(
            "/mcp", headers={"Authorization": "Bearer test-mcp-key"}
        )
        assert response.status_code not in (401, 404, 421, 500)

        # Removed /mcp/mcp double mount must return 404 (with or without Bearer token)
        for headers in ({}, {"Authorization": "Bearer test-mcp-key"}):
            double_mount = await client.post("/mcp/mcp", headers=headers)
            assert double_mount.status_code == 404

        sse_resp = await client.get(
            "/sse", headers={"Authorization": "Bearer test-mcp-key"}
        )
        assert sse_resp.status_code == 404


@pytest.mark.asyncio
async def test_health_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
