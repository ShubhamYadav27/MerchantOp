import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app.mcp.server import mcp_server


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "args"),
    [
        ("list_orders", {"page": 0}),
        ("list_orders", {"per_page": 51}),
        ("list_orders", {"search": ""}),
        ("list_orders", {"search": "   "}),
        ("list_orders", {"search": "x" * 101}),
        ("list_orders", {"search": 123}),
        ("list_orders", {"status": ""}),
        ("list_orders", {"status": "   "}),
        ("list_orders", {"status": "bad status"}),
        ("list_orders", {"status": "COMPLETED"}),
        ("list_orders", {"status": "invalid!"}),
        ("list_orders", {"page": 1.5}),
        ("list_orders", {"page": True}),
        ("get_order", {}),
        ("get_order", {"order_id": 0}),
        ("get_order", {"order_id": -1}),
        ("get_order", {"order_id": True}),
        ("get_order", {"order_id": False}),
        ("get_order", {"order_id": 1.5}),
        ("get_order", {"order_id": "10"}),
        ("search_products", {"search": ""}),
        ("search_products", {"search": "   "}),
        ("search_products", {"search": "x" * 101}),
        ("search_products", {"search": 99}),
        ("search_products", {"search": "x", "page": 0}),
        ("search_products", {"search": "x", "per_page": -1}),
        ("search_products", {"search": "x", "per_page": 51}),
        ("get_product", {}),
        ("get_product", {"product_id": 0}),
        ("get_product", {"product_id": -5}),
        ("get_product", {"product_id": True}),
        ("get_product", {"product_id": 2.5}),
        ("get_product", {"product_id": "20"}),
        ("low_stock_products", {"threshold": -1}),
        ("low_stock_products", {"threshold": 101}),
        ("low_stock_products", {"threshold": True}),
        ("low_stock_products", {"threshold": False}),
        ("low_stock_products", {"threshold": 1.5}),
        ("low_stock_products", {"threshold": "5"}),
    ],
)
async def test_call_tool_validation_rejects_invalid_inputs(
    tool_name: str, args: dict[str, object]
) -> None:
    with pytest.raises(ToolError):
        await mcp_server.call_tool(tool_name, args)
