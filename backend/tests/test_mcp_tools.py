from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app.exceptions import (
    AuthenticationError,
    ConfigurationError,
    UpstreamServerError,
)
from app.mcp import tools
from app.models.orders import Order, OrderSummary
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary


@pytest.fixture
def mock_order_service(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock_service = AsyncMock()

    @asynccontextmanager
    async def mock_get_order_service() -> AsyncGenerator[MagicMock, None]:
        yield mock_service

    monkeypatch.setattr(tools, "get_order_service", mock_get_order_service)
    return mock_service


@pytest.fixture
def mock_product_service(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock_service = AsyncMock()

    @asynccontextmanager
    async def mock_get_product_service() -> AsyncGenerator[MagicMock, None]:
        yield mock_service

    monkeypatch.setattr(tools, "get_product_service", mock_get_product_service)
    return mock_service


@pytest.mark.asyncio
async def test_list_orders_tool(mock_order_service: MagicMock) -> None:
    summaries = [OrderSummary(id=1, status="processing", currency="USD", total="10.00")]
    mock_order_service.list_orders.return_value = PaginatedResponse(
        items=summaries, page=1, per_page=10
    )

    res = await tools.list_orders(
        page=1, per_page=10, status="processing", search="test"
    )

    mock_order_service.list_orders.assert_called_once_with(
        page=1, per_page=10, status="processing", search="test"
    )
    assert isinstance(res, PaginatedResponse)
    assert len(res.items) == 1
    assert res.items[0].id == 1


@pytest.mark.asyncio
async def test_get_order_tool(mock_order_service: MagicMock) -> None:
    order = Order(
        id=10, status="completed", currency="USD", total="50.00", customer_id=5
    )
    mock_order_service.get_order.return_value = order

    res = await tools.get_order(order_id=10)

    mock_order_service.get_order.assert_called_once_with(10)
    assert isinstance(res, Order)
    assert res.id == 10


@pytest.mark.asyncio
async def test_search_products_tool(mock_product_service: MagicMock) -> None:
    summaries = [
        ProductSummary(
            id=2,
            name="Widget",
            sku="W-1",
            price="10",
            stock_status="instock",
            status="publish",
        )
    ]
    mock_product_service.list_products.return_value = PaginatedResponse(
        items=summaries, page=1, per_page=10
    )

    res = await tools.search_products(search="Widget", page=1, per_page=10)

    mock_product_service.list_products.assert_called_once_with(
        page=1, per_page=10, search="Widget"
    )
    assert isinstance(res, PaginatedResponse)
    assert res.items[0].name == "Widget"


@pytest.mark.asyncio
async def test_get_product_tool(mock_product_service: MagicMock) -> None:
    product = Product(
        id=20,
        name="Big Widget",
        sku="BW-1",
        price="100",
        regular_price="100",
        sale_price="",
        manage_stock=False,
        stock_status="instock",
        status="publish",
    )
    mock_product_service.get_product.return_value = product

    res = await tools.get_product(product_id=20)

    mock_product_service.get_product.assert_called_once_with(20)
    assert isinstance(res, Product)
    assert res.id == 20


@pytest.mark.asyncio
async def test_low_stock_products_tool(mock_product_service: MagicMock) -> None:
    summaries = [
        ProductSummary(
            id=3,
            name="Widget",
            sku="W-1",
            price="10",
            stock_status="instock",
            stock_quantity=1,
            status="publish",
        )
    ]
    mock_product_service.find_low_stock_products.return_value = LowStockResponse(
        items=summaries,
        page=1,
        per_page=50,
        scanned_items=1,
        scanned_pages=1,
        truncated=False,
    )

    res = await tools.low_stock_products(threshold=5)

    mock_product_service.find_low_stock_products.assert_called_once_with(threshold=5)
    assert isinstance(res, LowStockResponse)
    assert len(res.items) == 1


@pytest.mark.asyncio
async def test_tool_error_sanitization(mock_order_service: MagicMock) -> None:
    mock_order_service.list_orders.side_effect = AuthenticationError("Secret leak!")

    with pytest.raises(ToolError) as exc_info:
        await tools.list_orders(page=1, per_page=10, status=None, search=None)
    assert str(exc_info.value) == "Merchant API authentication failed."
    assert "Secret leak!" not in str(exc_info.value)

    mock_order_service.get_order.side_effect = UpstreamServerError("Secret API failed")

    with pytest.raises(ToolError) as exc_info_2:
        await tools.get_order(order_id=5)
    assert str(exc_info_2.value) == "Merchant API is temporarily unavailable."
    assert "Secret API" not in str(exc_info_2.value)

    mock_order_service.get_order.side_effect = ConfigurationError(
        "WooCommerce store URL redirected to https://internal.example"
    )
    with pytest.raises(ToolError) as exc_info_3:
        await tools.get_order(order_id=5)
    assert str(exc_info_3.value) == "Merchant API is misconfigured."
    assert "internal.example" not in str(exc_info_3.value)
