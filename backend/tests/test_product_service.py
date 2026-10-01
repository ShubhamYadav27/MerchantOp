from unittest.mock import AsyncMock

import pytest

from app.clients.woocommerce import WooCommerceClient
from app.models.pagination import PaginatedResponse
from app.models.products import Product, ProductSummary
from app.services.products import ProductService


@pytest.fixture
def mock_client() -> WooCommerceClient:
    client = AsyncMock(spec=WooCommerceClient)
    return client


@pytest.mark.asyncio
async def test_list_products(mock_client: WooCommerceClient) -> None:
    raw_products = [
        {
            "id": 1,
            "name": "Widget",
            "sku": "W-1",
            "price": "10.00",
            "stock_status": "instock",
            "status": "publish",
        }
    ]
    mock_client.list_products.return_value = raw_products  # type: ignore

    service = ProductService(client=mock_client)
    result = await service.list_products(
        page=1, per_page=10, search="Widget", stock_status="instock"
    )

    mock_client.list_products.assert_called_once_with(page=1, per_page=10, search="Widget", stock_status="instock")  # type: ignore

    assert isinstance(result, PaginatedResponse)
    assert len(result.items) == 1
    assert isinstance(result.items[0], ProductSummary)


@pytest.mark.asyncio
async def test_get_product(mock_client: WooCommerceClient) -> None:
    raw_product = {
        "id": 2,
        "name": "Widget 2",
        "sku": "W-2",
        "price": "10.00",
        "regular_price": "10.00",
        "sale_price": "",
        "manage_stock": False,
        "stock_status": "instock",
        "status": "publish",
    }
    mock_client.get_product.return_value = raw_product  # type: ignore

    service = ProductService(client=mock_client)
    result = await service.get_product(2)

    mock_client.get_product.assert_called_once_with(2)  # type: ignore
    assert isinstance(result, Product)
    assert result.id == 2


@pytest.mark.asyncio
async def test_find_low_stock_products(mock_client: WooCommerceClient) -> None:
    raw_products = [
        # Match: manage_stock=True, quantity=2 (below threshold 5)
        {"id": 1, "name": "Low Stock", "manage_stock": True, "stock_quantity": 2},
        # Match: manage_stock=True, quantity=5 (equal to threshold 5)
        {"id": 2, "name": "Exact Stock", "manage_stock": True, "stock_quantity": 5},
        # Exclude: manage_stock=True, quantity=10 (above threshold 5)
        {"id": 3, "name": "High Stock", "manage_stock": True, "stock_quantity": 10},
        # Exclude: manage_stock=False
        {"id": 4, "name": "Unmanaged", "manage_stock": False, "stock_quantity": 1},
        # Exclude: stock_quantity=null
        {"id": 5, "name": "Null Stock", "manage_stock": True, "stock_quantity": None},
        # Exclude: invalid numeric
        {"id": 6, "name": "Bad Stock", "manage_stock": True, "stock_quantity": "lots"},
    ]
    mock_client.list_products.return_value = raw_products  # type: ignore

    service = ProductService(client=mock_client)
    result = await service.find_low_stock_products(threshold=5, page=1, per_page=50)

    # Assert calls
    mock_client.list_products.assert_called_once_with(page=1, per_page=50)  # type: ignore

    # Assert filtered logic
    assert len(result.items) == 2
    assert result.items[0].id == 1
    assert result.items[1].id == 2


@pytest.mark.asyncio
async def test_find_low_stock_empty(mock_client: WooCommerceClient) -> None:
    mock_client.list_products.return_value = None  # type: ignore
    service = ProductService(client=mock_client)
    result = await service.find_low_stock_products(threshold=5)
    assert len(result.items) == 0
