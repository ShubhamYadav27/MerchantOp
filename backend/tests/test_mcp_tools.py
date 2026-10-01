import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.exceptions import AuthenticationError, UpstreamServerError
from app.mcp import tools
from app.models.orders import Order, OrderSummary
from app.models.pagination import PaginatedResponse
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
        page=1, per_page=10, status="processing", search_query="test"
    )

    mock_order_service.list_orders.assert_called_once_with(
        page=1, per_page=10, status="processing", search="test"
    )
    data = json.loads(res)
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == 1


@pytest.mark.asyncio
async def test_get_order_tool(mock_order_service: MagicMock) -> None:
    order = Order(
        id=10, status="completed", currency="USD", total="50.00", customer_id=5
    )
    mock_order_service.get_order.return_value = order

    res = await tools.get_order(order_id=10)

    mock_order_service.get_order.assert_called_once_with(10)
    data = json.loads(res)
    assert data["id"] == 10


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

    res = await tools.search_products(query="Widget", page=1, per_page=10)

    mock_product_service.list_products.assert_called_once_with(
        page=1, per_page=10, search="Widget"
    )
    data = json.loads(res)
    assert data["items"][0]["name"] == "Widget"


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
    data = json.loads(res)
    assert data["id"] == 20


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
    mock_product_service.find_low_stock_products.return_value = PaginatedResponse(
        items=summaries, page=1, per_page=50
    )

    res = await tools.low_stock_products(threshold=5)

    mock_product_service.find_low_stock_products.assert_called_once_with(threshold=5)
    data = json.loads(res)
    assert len(data["items"]) == 1


@pytest.mark.asyncio
async def test_tool_error_sanitization(mock_order_service: MagicMock) -> None:
    mock_order_service.list_orders.side_effect = AuthenticationError("Secret leak!")

    res = await tools.list_orders(page=1, per_page=10, status=None, search_query=None)
    data = json.loads(res)
    assert data["error"] == "Merchant API authentication failed."
    assert "Secret leak!" not in res

    mock_order_service.get_order.side_effect = UpstreamServerError("Secret API failed")

    res = await tools.get_order(order_id=5)
    data = json.loads(res)
    assert data["error"] == "Merchant API is temporarily unavailable."
    assert "Secret API" not in res
