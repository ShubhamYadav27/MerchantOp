import asyncio

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient

from app.clients.woocommerce import WooCommerceClient, get_shared_http_client
from app.exceptions import NotFoundError
from app.main import create_app
from app.mcp.tools import get_order_service

API_HEADERS = {"X-Internal-API-Key": "test-internal-key"}


@pytest.mark.asyncio
@respx.mock
async def test_shared_client_created_reused_and_closed_in_lifespan() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(json=[])
    fresh_app = create_app()

    captured_client: httpx.AsyncClient | None = None
    async with fresh_app.router.lifespan_context(fresh_app):
        captured_client = fresh_app.state.wc_http_client
        assert isinstance(captured_client, httpx.AsyncClient)
        assert not captured_client.is_closed
        assert get_shared_http_client() is captured_client
        assert captured_client.follow_redirects is False
        assert captured_client.timeout.connect == 5.0

        transport = ASGITransport(app=fresh_app)
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            r1 = await http.get("/api/orders", headers=API_HEADERS)
            r2 = await http.get("/api/orders", headers=API_HEADERS)
            assert r1.status_code == 200
            assert r2.status_code == 200
            assert fresh_app.state.wc_http_client is captured_client
            assert not captured_client.is_closed

        # MCP tool service also reuses the shared client without closing it
        async with get_order_service() as svc:
            assert svc.client._client is captured_client
        assert captured_client is not None
        assert not captured_client.is_closed

    assert captured_client is not None
    assert captured_client.is_closed
    assert fresh_app.state.wc_http_client is None
    assert get_shared_http_client() is None


@pytest.mark.asyncio
@respx.mock
async def test_shared_client_not_leaked_on_http_error_or_cancellation() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/999").respond(status_code=404)
    fresh_app = create_app()

    captured_client: httpx.AsyncClient | None = None
    with pytest.raises(asyncio.CancelledError):
        async with fresh_app.router.lifespan_context(fresh_app):
            captured_client = fresh_app.state.wc_http_client
            async with get_order_service() as svc:
                with pytest.raises(NotFoundError):
                    await svc.get_order(999)
            raise asyncio.CancelledError()

    assert captured_client is not None
    assert captured_client.is_closed
    assert fresh_app.state.wc_http_client is None
    assert get_shared_http_client() is None


@pytest.mark.asyncio
@respx.mock
async def test_injected_vs_owned_client_cleanup() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(json=[])

    # Injected client stays open when WooCommerceClient.close() is called
    injected = httpx.AsyncClient(follow_redirects=False)
    wc_injected = WooCommerceClient(client=injected)
    await wc_injected.list_orders()
    await wc_injected.close()
    assert not injected.is_closed
    await injected.aclose()

    # Owned fallback client is closed cleanly by WooCommerceClient.close()
    wc_owned = WooCommerceClient()
    await wc_owned.list_orders()
    internal_client = wc_owned._client
    assert internal_client is not None
    assert not internal_client.is_closed
    await wc_owned.close()
    assert internal_client.is_closed
