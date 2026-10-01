import pytest

from app.mcp.server import mcp_server


@pytest.mark.asyncio
async def test_call_tool_validation_bounds() -> None:
    # mcp_server.call_tool parses and validates args
    # 1. list_orders invalid page
    with pytest.raises(Exception):
        await mcp_server.call_tool("list_orders", {"page": 0})

    # list_orders per_page > 50
    with pytest.raises(Exception):
        await mcp_server.call_tool("list_orders", {"per_page": 51})

    # search_query maxLength
    with pytest.raises(Exception):
        await mcp_server.call_tool("list_orders", {"search_query": "x" * 101})

    # get_order order_id <= 0
    with pytest.raises(Exception):
        await mcp_server.call_tool("get_order", {"order_id": 0})

    # search_products per_page
    with pytest.raises(Exception):
        await mcp_server.call_tool("search_products", {"query": "x", "per_page": -1})

    # get_product product_id <= 0
    with pytest.raises(Exception):
        await mcp_server.call_tool("get_product", {"product_id": -5})

    # low_stock_products threshold bounds
    with pytest.raises(Exception):
        await mcp_server.call_tool("low_stock_products", {"threshold": -1})
    with pytest.raises(Exception):
        await mcp_server.call_tool("low_stock_products", {"threshold": 10001})


@pytest.mark.asyncio
async def test_strict_types_rejected() -> None:
    # float 1.5 should be rejected for StrictInt
    with pytest.raises(Exception):
        await mcp_server.call_tool("get_order", {"order_id": 1.5})

    with pytest.raises(Exception):
        await mcp_server.call_tool("list_orders", {"page": 1.5})
