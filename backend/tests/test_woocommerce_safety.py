import httpx
import pytest
import respx

from app.clients.woocommerce import WooCommerceClient
from app.config import settings
from app.exceptions import ConfigurationError


@pytest.fixture
def configured_creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "https://example.com")
    monkeypatch.setattr(settings, "woocommerce_consumer_key", "ck_test")
    monkeypatch.setattr(settings, "woocommerce_consumer_secret", "cs_test")


@pytest.mark.asyncio
async def test_woocommerce_client_https_enforcement(
    monkeypatch: pytest.MonkeyPatch, configured_creds: None
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", "http://example.com")
    with pytest.raises(ConfigurationError, match="must use HTTPS"):
        WooCommerceClient()

    # Exact permitted local HTTP hosts should pass
    for local_url, expected in (
        ("http://localhost:8000", "http://localhost:8000/wp-json/wc/v3"),
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080/wp-json/wc/v3"),
        ("http://[::1]:8000", "http://[::1]:8000/wp-json/wc/v3"),
    ):
        monkeypatch.setattr(settings, "woocommerce_store_url", local_url)
        client = WooCommerceClient()
        assert client.base_url == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://localhost.evil.com",
        "http://127.0.0.1.nip.io",
        "http://evil-localhost.com",
        "ftp://example.com",
        "javascript:alert(1)",
        "https://user:pass@example.com",
        "https://example.com:99999",
        "https://example.com:abc",
        "https://",
        "not a url",
        "https://example.com?foo=bar",
        "https://example.com#frag",
        "https://example.com\n/evil",
    ],
)
async def test_woocommerce_client_rejects_unsafe_or_malformed_urls(
    monkeypatch: pytest.MonkeyPatch,
    configured_creds: None,
    unsafe_url: str,
) -> None:
    monkeypatch.setattr(settings, "woocommerce_store_url", unsafe_url)
    with pytest.raises(ConfigurationError):
        WooCommerceClient()


@pytest.mark.asyncio
async def test_woocommerce_client_rejects_non_get(configured_creds: None) -> None:
    client = WooCommerceClient()
    for verb in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ValueError, match="strictly read-only"):
            await client._request(verb, "orders")


@pytest.mark.asyncio
async def test_woocommerce_client_rejects_arbitrary_urls_and_traversal(
    configured_creds: None,
) -> None:
    client = WooCommerceClient()
    for bad_path in (
        "https://evil.com/orders",
        "//evil.com/orders",
        "../wp/v2/users",
        "orders/../../users",
        "orders?consumer_key=evil",
    ):
        with pytest.raises(ValueError, match="Arbitrary URLs are not allowed"):
            await client._request("GET", bad_path)


@pytest.mark.asyncio
@respx.mock
async def test_woocommerce_client_blocks_redirects_without_forwarding_creds(
    configured_creds: None,
) -> None:
    src_route = respx.get("https://example.com/wp-json/wc/v3/orders").mock(
        return_value=httpx.Response(
            302,
            headers={"Location": "https://attacker.example/steal?secret=leak"},
        )
    )
    redirect_target = respx.get("https://attacker.example/steal").mock(
        return_value=httpx.Response(200, json=[])
    )

    client = WooCommerceClient()
    with pytest.raises(ConfigurationError, match="HTTP redirect") as exc_info:
        await client.list_orders()

    assert src_route.called
    assert not redirect_target.called
    assert "attacker.example" not in str(exc_info.value)
    assert "secret=leak" not in str(exc_info.value)
    await client.close()
