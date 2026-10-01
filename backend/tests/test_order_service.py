from unittest.mock import AsyncMock

import pytest

from app.clients.woocommerce import WooCommerceClient
from app.models.orders import Order, OrderSummary
from app.models.pagination import PaginatedResponse
from app.services.orders import OrderService


@pytest.fixture
def mock_client() -> WooCommerceClient:
    client = AsyncMock(spec=WooCommerceClient)
    return client


@pytest.mark.asyncio
async def test_list_orders(mock_client: WooCommerceClient) -> None:
    # Setup mock
    raw_orders = [
        {
            "id": 10,
            "status": "processing",
            "currency": "USD",
            "total": "100.00",
            "billing": {"email": "test@example.com"},
            "line_items": [{"quantity": 2}, {"quantity": 1}],
        }
    ]
    mock_client.list_orders.return_value = raw_orders  # type: ignore

    service = OrderService(client=mock_client)
    result = await service.list_orders(
        page=1, per_page=10, status="processing", search="test"
    )

    # Assert client called correctly
    mock_client.list_orders.assert_called_once_with(page=1, per_page=10, status="processing", search="test")  # type: ignore

    # Assert normalization
    assert isinstance(result, PaginatedResponse)
    assert len(result.items) == 1

    summary = result.items[0]
    assert isinstance(summary, OrderSummary)
    assert summary.id == 10
    assert summary.line_items_count == 3
    assert not hasattr(summary, "billing")


@pytest.mark.asyncio
async def test_list_orders_empty(mock_client: WooCommerceClient) -> None:
    mock_client.list_orders.return_value = None  # type: ignore
    service = OrderService(client=mock_client)
    result = await service.list_orders()
    assert len(result.items) == 0


@pytest.mark.asyncio
async def test_get_order(mock_client: WooCommerceClient) -> None:
    raw_order = {
        "id": 20,
        "status": "completed",
        "currency": "USD",
        "total": "50.00",
        "customer_id": 1,
        "billing": {"email": "test@example.com"},
    }
    mock_client.get_order.return_value = raw_order  # type: ignore

    service = OrderService(client=mock_client)
    result = await service.get_order(20)

    mock_client.get_order.assert_called_once_with(20)  # type: ignore
    assert isinstance(result, Order)
    assert result.id == 20
    assert not hasattr(result, "billing")
