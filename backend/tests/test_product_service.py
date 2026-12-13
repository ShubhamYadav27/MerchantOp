from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from app.clients.woocommerce import PaginationMeta, WooCommerceClient
from app.config import settings
from app.exceptions import InvalidResponseError, TimeoutError
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary
from app.services.products import ProductService, _parse_stock_quantity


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
        # Exclude: boolean stock (True == 1 in Python int!)
        {
            "id": 7,
            "name": "Bool Stock True",
            "manage_stock": True,
            "stock_quantity": True,
        },
        {
            "id": 8,
            "name": "Bool Stock False",
            "manage_stock": True,
            "stock_quantity": False,
        },
        # Include: finite float stock below threshold
        {"id": 9, "name": "Float Stock", "manage_stock": True, "stock_quantity": 2.5},
        # Exclude: finite float stock above threshold
        {"id": 10, "name": "Float Above", "manage_stock": True, "stock_quantity": 5.5},
        # Include: finite float stock equal to threshold
        {"id": 11, "name": "Float Equal", "manage_stock": True, "stock_quantity": 5.0},
        # Exclude: variation-only record
        {
            "id": 12,
            "type": "variation",
            "name": "Variation Item",
            "manage_stock": True,
            "stock_quantity": 1.5,
        },
        # Exclude: unmanaged float stock
        {
            "id": 13,
            "name": "Unmanaged Float",
            "manage_stock": False,
            "stock_quantity": 1.5,
        },
        # Exclude: variable parent with manage_stock=False (no inferred variation stock)
        {
            "id": 14,
            "type": "variable",
            "name": "Variable Parent",
            "manage_stock": False,
            "stock_quantity": None,
        },
    ]
    mock_client.list_products.return_value = raw_products  # type: ignore

    service = ProductService(client=mock_client)
    result = await service.find_low_stock_products(threshold=5, page=1, per_page=50)

    mock_client.list_products.assert_called_once_with(page=1, per_page=50)  # type: ignore
    assert isinstance(result, LowStockResponse)
    assert [item.id for item in result.items] == [1, 2, 9, 11]
    assert [item.stock_quantity for item in result.items] == [2, 5, 2.5, 5.0]
    assert result.scanned_items == 14
    assert result.scanned_pages == 1
    assert result.truncated is False


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        (2, 2),
        (2.0, 2.0),
        (2.5, 2.5),
        (0.5, 0.5),
        ("2", 2),
        ("2.0", 2.0),
        ("2.5", 2.5),
        (True, None),
        (False, None),
        (None, None),
        (float("nan"), None),
        (float("inf"), None),
        (float("-inf"), None),
        ("NaN", None),
        ("Infinity", None),
        ("", None),
        ("abc", None),
    ],
)
def test_parse_stock_quantity_accepts_finite_numbers_and_rejects_invalid(
    raw_value: object, expected: float | None
) -> None:
    parsed = _parse_stock_quantity(raw_value)
    assert parsed == expected
    if isinstance(expected, int):
        assert type(parsed) is int
    elif isinstance(expected, float):
        assert type(parsed) is float


@pytest.mark.asyncio
async def test_find_low_stock_numeric_edge_cases_and_threshold_zero(
    mock_client: WooCommerceClient,
) -> None:
    mock_client.list_products.return_value = [  # type: ignore
        {"id": 1, "name": "Int Two", "manage_stock": True, "stock_quantity": 2},
        {"id": 2, "name": "Float Two", "manage_stock": True, "stock_quantity": 2.0},
        {"id": 3, "name": "Float Half", "manage_stock": True, "stock_quantity": 0.5},
        {"id": 4, "name": "Str Two", "manage_stock": True, "stock_quantity": "2"},
        {
            "id": 5,
            "name": "Str Two Point Zero",
            "manage_stock": True,
            "stock_quantity": "2.0",
        },
        {
            "id": 6,
            "name": "Str Two Five",
            "manage_stock": True,
            "stock_quantity": "2.5",
        },
        {"id": 7, "name": "Bool True", "manage_stock": True, "stock_quantity": True},
        {"id": 8, "name": "Bool False", "manage_stock": True, "stock_quantity": False},
        {"id": 9, "name": "None", "manage_stock": True, "stock_quantity": None},
        {"id": 10, "name": "NaN", "manage_stock": True, "stock_quantity": float("nan")},
        {"id": 11, "name": "Inf", "manage_stock": True, "stock_quantity": float("inf")},
        {
            "id": 12,
            "name": "NegInf",
            "manage_stock": True,
            "stock_quantity": float("-inf"),
        },
        {"id": 13, "name": "Str NaN", "manage_stock": True, "stock_quantity": "NaN"},
        {
            "id": 14,
            "name": "Str Inf",
            "manage_stock": True,
            "stock_quantity": "Infinity",
        },
        {"id": 15, "name": "Empty", "manage_stock": True, "stock_quantity": ""},
        {"id": 16, "name": "NonNumeric", "manage_stock": True, "stock_quantity": "abc"},
        {"id": 17, "name": "Above", "manage_stock": True, "stock_quantity": 2.51},
    ]
    service = ProductService(client=mock_client)
    res_t25_check = await service.find_low_stock_products(threshold=2)
    assert [item.id for item in res_t25_check.items] == [1, 2, 3, 4, 5]

    mock_client.list_products.return_value = [  # type: ignore
        {"id": 1, "name": "Out Int", "manage_stock": True, "stock_quantity": 0},
        {"id": 2, "name": "Out Float", "manage_stock": True, "stock_quantity": 0.0},
        {
            "id": 3,
            "name": "Half Above Zero",
            "manage_stock": True,
            "stock_quantity": 0.5,
        },
        {"id": 4, "name": "Bool False", "manage_stock": True, "stock_quantity": False},
    ]
    res_zero = await service.find_low_stock_products(threshold=0)
    assert [item.id for item in res_zero.items] == [1, 2]


@pytest.mark.asyncio
@respx.mock
async def test_find_low_stock_mixed_int_and_float_across_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    page1 = [
        {"id": 1, "name": "Int Low", "manage_stock": True, "stock_quantity": 3},
        {"id": 2, "name": "Float Equal", "manage_stock": True, "stock_quantity": 5.0},
        {
            "id": 3,
            "name": "Bool Excluded",
            "manage_stock": True,
            "stock_quantity": True,
        },
        *[
            {
                "id": 100 + i,
                "name": f"Full{i}",
                "manage_stock": True,
                "stock_quantity": 20,
            }
            for i in range(47)
        ],
    ]
    page2 = [
        {"id": 4, "name": "Float Low", "manage_stock": True, "stock_quantity": 2.5},
        {
            "id": 5,
            "name": "Str Float Low",
            "manage_stock": True,
            "stock_quantity": "0.5",
        },
        {
            "id": 6,
            "name": "Str Inf Excluded",
            "manage_stock": True,
            "stock_quantity": "Infinity",
        },
        {"id": 7, "name": "Float High", "manage_stock": True, "stock_quantity": 5.1},
    ]

    respx.get(
        "https://example.com/wp-json/wc/v3/products",
        params={"page": "1", "per_page": "50"},
    ).mock(
        return_value=httpx.Response(
            200,
            json=page1,
            headers={"X-WP-Total": "54", "X-WP-TotalPages": "2"},
        )
    )
    respx.get(
        "https://example.com/wp-json/wc/v3/products",
        params={"page": "2", "per_page": "50"},
    ).mock(
        return_value=httpx.Response(
            200,
            json=page2,
            headers={"X-WP-Total": "54", "X-WP-TotalPages": "2"},
        )
    )

    client = WooCommerceClient(max_retries=0)
    service = ProductService(client=client)
    res = await service.find_low_stock_products(threshold=5)
    await client.close()

    assert res.scanned_pages == 2
    assert res.scanned_items == 54
    assert res.truncated is False
    assert [(item.id, item.stock_quantity) for item in res.items] == [
        (1, 3),
        (2, 5.0),
        (4, 2.5),
        (5, 0.5),
    ]


@pytest.mark.asyncio
async def test_find_low_stock_threshold_zero_and_invalid(
    mock_client: WooCommerceClient,
) -> None:
    mock_client.list_products.return_value = [  # type: ignore
        {"id": 1, "name": "Out", "manage_stock": True, "stock_quantity": 0},
        {"id": 2, "name": "One", "manage_stock": True, "stock_quantity": 1},
    ]
    service = ProductService(client=mock_client)
    res_zero = await service.find_low_stock_products(threshold=0)
    assert [item.id for item in res_zero.items] == [1]

    for bad_threshold in (-1, 101, True):
        with pytest.raises(ValueError):
            await service.find_low_stock_products(threshold=bad_threshold)


@pytest.mark.asyncio
async def test_find_low_stock_empty(mock_client: WooCommerceClient) -> None:
    mock_client.list_products.return_value = None  # type: ignore
    service = ProductService(client=mock_client)
    result = await service.find_low_stock_products(threshold=5)
    assert len(result.items) == 0
    assert result.scanned_items == 0
    assert result.truncated is False


@pytest.mark.asyncio
@respx.mock
async def test_find_low_stock_exact_250_not_truncated_with_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    def make_page(p: int) -> list[dict[str, object]]:
        start = (p - 1) * 50 + 1
        return [
            {
                "id": start + i,
                "name": f"P{start + i}",
                "manage_stock": True,
                "stock_quantity": 1 if i == 0 else 20,
            }
            for i in range(50)
        ]

    for p in range(1, 6):
        respx.get(
            "https://example.com/wp-json/wc/v3/products",
            params={"page": str(p), "per_page": "50"},
        ).mock(
            return_value=httpx.Response(
                200,
                json=make_page(p),
                headers={"X-WP-Total": "250", "X-WP-TotalPages": "5"},
            )
        )

    client = WooCommerceClient(max_retries=0)
    service = ProductService(client=client)
    res = await service.find_low_stock_products(threshold=5)
    await client.close()

    assert res.scanned_pages == 5
    assert res.scanned_items == 250
    assert len(res.items) == 5
    assert len({item.id for item in res.items}) == 5
    assert res.total_items == 250
    assert res.total_pages == 5
    assert res.truncated is False


@pytest.mark.asyncio
@respx.mock
async def test_find_low_stock_over_250_capped_and_truncated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    for p in range(1, 6):
        respx.get(
            "https://example.com/wp-json/wc/v3/products",
            params={"page": str(p), "per_page": "50"},
        ).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "id": (p - 1) * 50 + i + 1,
                        "name": f"P{p}-{i}",
                        "manage_stock": True,
                        "stock_quantity": 2 if i == 0 else 50,
                    }
                    for i in range(50)
                ],
                headers={"X-WP-Total": "300", "X-WP-TotalPages": "6"},
            )
        )
    page6_route = respx.get(
        "https://example.com/wp-json/wc/v3/products",
        params={"page": "6", "per_page": "50"},
    ).mock(return_value=httpx.Response(200, json=[]))

    client = WooCommerceClient(max_retries=0)
    service = ProductService(client=client)
    res = await service.find_low_stock_products(threshold=5)
    await client.close()

    assert not page6_route.called
    assert res.scanned_pages == 5
    assert res.scanned_items == 250
    assert len(res.items) == 5
    assert res.truncated is True


@pytest.mark.asyncio
@respx.mock
async def test_find_low_stock_missing_and_malformed_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    # 5 full pages with malformed metadata -> cannot confirm end, so truncated=True
    for p in range(1, 6):
        respx.get(
            "https://example.com/wp-json/wc/v3/products",
            params={"page": str(p), "per_page": "50"},
        ).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "id": (p - 1) * 50 + i + 1,
                        "name": "Item",
                        "manage_stock": True,
                        "stock_quantity": 100,
                    }
                    for i in range(50)
                ],
                headers={"X-WP-Total": "bad", "X-WP-TotalPages": "bad"},
            )
        )

    client = WooCommerceClient(max_retries=0)
    service = ProductService(client=client)
    res = await service.find_low_stock_products(threshold=5)
    await client.close()

    assert res.scanned_pages == 5
    assert res.scanned_items == 250
    assert res.total_items is None
    assert res.total_pages is None
    assert res.truncated is True


@pytest.mark.asyncio
async def test_find_low_stock_mid_scan_failure_fails_fast(
    mock_client: WooCommerceClient,
) -> None:
    mock_client.last_pagination = PaginationMeta(total_items=100, total_pages=2)
    mock_client.list_products.side_effect = [  # type: ignore
        [{"id": 1, "name": "Match", "manage_stock": True, "stock_quantity": 1}] * 50,
        TimeoutError("Page 2 timed out"),
    ]

    service = ProductService(client=mock_client)
    with pytest.raises(TimeoutError):
        await service.find_low_stock_products(threshold=5)


@pytest.mark.asyncio
async def test_product_service_rejects_malformed_payload(
    mock_client: WooCommerceClient,
) -> None:
    mock_client.get_product.return_value = ["unexpected-list"]  # type: ignore
    service = ProductService(client=mock_client)
    with pytest.raises(InvalidResponseError):
        await service.get_product(1)
