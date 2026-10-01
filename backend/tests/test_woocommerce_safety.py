import pytest

from app.clients.woocommerce import WooCommerceClient
from app.exceptions import ConfigurationError


@pytest.mark.asyncio
async def test_woocommerce_client_https_enforcement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "woocommerce_store_url", "http://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    with pytest.raises(ConfigurationError, match="must use HTTPS"):
        WooCommerceClient()

    # localhost should pass
    monkeypatch.setattr(settings, "woocommerce_store_url", "http://localhost:8000")
    client = WooCommerceClient()
    assert client.base_url == "http://localhost:8000/wp-json/wc/v3"


@pytest.mark.asyncio
async def test_woocommerce_client_rejects_non_get(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    client = WooCommerceClient()

    with pytest.raises(ValueError, match="strictly read-only"):
        await client._request("POST", "orders")


@pytest.mark.asyncio
async def test_woocommerce_client_rejects_arbitrary_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")

    client = WooCommerceClient()

    with pytest.raises(ValueError, match="Arbitrary URLs are not allowed"):
        await client._request("GET", "https://evil.com/orders")
