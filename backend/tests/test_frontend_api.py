import pytest
import respx
from httpx import ASGITransport, AsyncClient

from app.main import app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@respx.mock
async def test_frontend_api_list_orders() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(
        json=[{"id": 100, "status": "completed", "total": "50.00", "currency": "USD"}]
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/orders?page=1&per_page=5")
        assert response.status_code == 200


@respx.mock
async def test_frontend_api_get_order() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/123").respond(
        json={
            "id": 123,
            "status": "completed",
            "total": "50.00",
            "currency": "USD",
            "customer_id": 10,
        }
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/orders/123")
        assert response.status_code == 200


@respx.mock
async def test_frontend_api_list_products() -> None:
    respx.get("https://example.com/wp-json/wc/v3/products").respond(
        json=[{"id": 200, "name": "Test Product", "price": "10.00"}]
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/products?page=1&per_page=5")
        assert response.status_code == 200


@respx.mock
async def test_frontend_api_get_product() -> None:
    respx.get("https://example.com/wp-json/wc/v3/products/456").respond(
        json={"id": 456, "name": "Test Product", "price": "10.00"}
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/products/456")
        assert response.status_code == 200


@respx.mock
async def test_frontend_api_low_stock_products() -> None:
    respx.get("https://example.com/wp-json/wc/v3/products").respond(
        json=[
            {
                "id": 200,
                "name": "Test Product",
                "manage_stock": True,
                "stock_quantity": 2,
            }
        ]
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/products/low-stock?threshold=5")
        assert response.status_code == 200


@respx.mock
async def test_frontend_api_not_found() -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders/999").respond(status_code=404)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/orders/999")
        assert response.status_code == 404


@respx.mock
async def test_frontend_api_invalid_input() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/orders/not-an-int")
        assert response.status_code == 422


@respx.mock
async def test_frontend_api_no_generic_proxy() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/orders")
        assert response.status_code == 405
        response = await client.get("/api/proxy")
        assert response.status_code == 404
