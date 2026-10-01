import httpx
import pytest
import respx

from app.clients.woocommerce import WooCommerceClient
from app.config import settings
from app.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    ConnectionError,
    InvalidResponseError,
    NotFoundError,
    RateLimitError,
    TimeoutError,
    UpstreamServerError,
)


@pytest.fixture
def mock_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")


@pytest.fixture
def mock_env_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "")


def test_missing_configuration(mock_env_missing: None) -> None:
    with pytest.raises(ConfigurationError):
        WooCommerceClient()


def test_store_url_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com/")
    assert settings.normalized_store_url == "https://example.com/wp-json/wc/v3"

    monkeypatch.setattr(
        settings, "woocommerce_store_url", "https://example.com/wp-json/wc/v3"
    )
    assert settings.normalized_store_url == "https://example.com/wp-json/wc/v3"


@pytest.mark.asyncio
@respx.mock
async def test_list_orders(mock_env: None) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").mock(
        return_value=httpx.Response(200, json=[{"id": 1, "status": "completed"}])
    )
    client = WooCommerceClient()
    result = await client.list_orders(page=1, per_page=10)
    assert len(result) == 1
    assert result[0]["id"] == 1
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_get_order(mock_env: None) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/123").mock(
        return_value=httpx.Response(200, json={"id": 123, "status": "processing"})
    )
    client = WooCommerceClient()
    result = await client.get_order(123)
    assert result["id"] == 123
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_list_products(mock_env: None) -> None:
    # Test pagination bounds
    route = respx.get(
        "https://example.com/wp-json/wc/v3/products",
        params={
            "page": "1",
            "per_page": "50",
            "search": "shirt",
            "stock_status": "instock",
        },
    ).mock(return_value=httpx.Response(200, json=[{"id": 1}]))

    client = WooCommerceClient()
    result = await client.list_products(
        page=1, per_page=100, search="shirt", stock_status="instock"
    )
    assert len(result) == 1
    assert route.called
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_get_product(mock_env: None) -> None:
    respx.get("https://example.com/wp-json/wc/v3/products/456").mock(
        return_value=httpx.Response(200, json={"id": 456})
    )
    client = WooCommerceClient()
    result = await client.get_product(456)
    assert result["id"] == 456
    await client.close()


@pytest.mark.asyncio
async def test_arbitrary_url_prevented(mock_env: None) -> None:
    client = WooCommerceClient()
    with pytest.raises(ValueError, match="Arbitrary URLs are not allowed"):
        await client._request("GET", "https://attacker.com")
    await client.close()


@pytest.mark.asyncio
async def test_only_get_allowed(mock_env: None) -> None:
    client = WooCommerceClient()
    with pytest.raises(ValueError, match="strictly read-only"):
        await client._request("POST", "orders")
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_error_mapping(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    client = WooCommerceClient()

    # 401
    respx.get(url).mock(return_value=httpx.Response(401))
    with pytest.raises(AuthenticationError):
        await client.list_orders()

    # 403
    respx.get(url).mock(return_value=httpx.Response(403))
    with pytest.raises(AuthorizationError):
        await client.list_orders()

    # 404
    respx.get(url).mock(return_value=httpx.Response(404))
    with pytest.raises(NotFoundError):
        await client.list_orders()

    # 429
    respx.get(url).mock(return_value=httpx.Response(429))
    with pytest.raises(RateLimitError):
        await client.list_orders()

    # 500
    respx.get(url).mock(return_value=httpx.Response(500))
    with pytest.raises(UpstreamServerError):
        await client.list_orders()

    # Invalid JSON
    respx.get(url).mock(return_value=httpx.Response(200, content=b"invalid json"))
    with pytest.raises(InvalidResponseError):
        await client.list_orders()

    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_network_errors(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    client = WooCommerceClient()

    respx.get(url).mock(side_effect=httpx.TimeoutException("timeout"))
    with pytest.raises(TimeoutError):
        await client.list_orders()

    respx.get(url).mock(side_effect=httpx.ConnectError("conn error"))
    with pytest.raises(ConnectionError):
        await client.list_orders()

    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_secrets_not_in_exceptions(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    client = WooCommerceClient()

    respx.get(url).mock(return_value=httpx.Response(401))

    try:
        await client.list_orders()
    except AuthenticationError as e:
        msg = str(e)
        assert "ck_test" not in msg
        assert "cs_test" not in msg

    await client.close()
