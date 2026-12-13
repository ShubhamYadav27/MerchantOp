import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from app.clients.woocommerce import PaginationMeta, WooCommerceClient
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
    client = WooCommerceClient(max_retries=0)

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
    client = WooCommerceClient(max_retries=0)

    respx.get(url).mock(side_effect=httpx.TimeoutException("timeout"))
    with pytest.raises(TimeoutError):
        await client.list_orders()

    respx.get(url).mock(side_effect=httpx.ConnectError("conn error"))
    with pytest.raises(ConnectionError):
        await client.list_orders()

    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_transient_5xx_retry_and_success(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    route = respx.get(url).mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(502),
            httpx.Response(
                200,
                json=[{"id": 10}],
                headers={"X-WP-Total": "15", "X-WP-TotalPages": "2"},
            ),
        ]
    )
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    client = WooCommerceClient(
        max_retries=3,
        sleep_fn=fake_sleep,
        jitter_fn=lambda a, b: 0.1,
    )
    result = await client.list_orders()
    assert result == [{"id": 10}]
    assert route.call_count == 3
    assert sleep_calls == [0.6, 1.1]
    assert client.last_pagination == PaginationMeta(total_items=15, total_pages=2)
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_exhausted_retry_attempts_and_max_cap(
    mock_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "woocommerce_max_retries", 99)
    url = "https://example.com/wp-json/wc/v3/orders"
    route = respx.get(url).mock(return_value=httpx.Response(503))
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    client = WooCommerceClient(sleep_fn=fake_sleep, jitter_fn=lambda a, b: 0.0)
    assert client.max_retries == 5
    with pytest.raises(UpstreamServerError):
        await client.list_orders()
    assert route.call_count == 6
    assert len(sleep_calls) == 5
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_429_retry_after_and_cap(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    route = respx.get(url).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(429, headers={"Retry-After": "120"}),
            httpx.Response(200, json=[]),
        ]
    )
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    client = WooCommerceClient(
        max_retries=3,
        sleep_fn=fake_sleep,
        jitter_fn=lambda a, b: 0.0,
    )
    result = await client.list_orders()
    assert result == []
    assert route.call_count == 3
    assert sleep_calls == [2.0, 10.0]
    await client.close()


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("status_code", "expected_exc", "content"),
    [
        (401, AuthenticationError, b"{}"),
        (403, AuthorizationError, b"{}"),
        (404, NotFoundError, b"{}"),
        (302, ConfigurationError, b""),
        (200, InvalidResponseError, b"not-json"),
    ],
)
async def test_non_retryable_responses_make_single_attempt(
    mock_env: None,
    status_code: int,
    expected_exc: type[Exception],
    content: bytes,
) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    route = respx.get(url).mock(
        return_value=httpx.Response(
            status_code, content=content, headers={"Location": "https://other.test"}
        )
    )
    sleep_mock = AsyncMock()
    client = WooCommerceClient(max_retries=3, sleep_fn=sleep_mock)

    with pytest.raises(expected_exc):
        await client.list_orders()

    assert route.call_count == 1
    sleep_mock.assert_not_called()
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_pagination_headers_missing_and_malformed(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    client = WooCommerceClient(max_retries=0)

    respx.get(url).mock(return_value=httpx.Response(200, json=[]))
    await client.list_orders()
    assert client.last_pagination == PaginationMeta(total_items=None, total_pages=None)

    respx.get(url).mock(
        return_value=httpx.Response(
            200,
            json=[],
            headers={"X-WP-Total": "invalid", "X-WP-TotalPages": "-3"},
        )
    )
    await client.list_orders()
    assert client.last_pagination == PaginationMeta(total_items=None, total_pages=None)
    await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_retry_does_not_swallow_cancellation(mock_env: None) -> None:
    url = "https://example.com/wp-json/wc/v3/orders"
    respx.get(url).mock(return_value=httpx.Response(503))

    async def cancel_sleep(_delay: float) -> None:
        raise asyncio.CancelledError()

    client = WooCommerceClient(max_retries=3, sleep_fn=cancel_sleep)
    with pytest.raises(asyncio.CancelledError):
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
