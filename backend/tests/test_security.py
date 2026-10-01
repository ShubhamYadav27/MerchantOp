import logging

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.security.rate_limit import limiter


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> None:
    limiter._history.clear()


@pytest.mark.asyncio
async def test_rate_limit_allows_under_limit() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Just hitting the streamable http endpoint directly without full MCP handshake
        # to trigger middleware
        for _ in range(3):
            response = await client.get("/mcp")
            assert response.status_code != 429


@pytest.mark.asyncio
async def test_rate_limit_blocks_over_limit() -> None:
    transport = ASGITransport(app=app)
    # temporarily reduce limit to 2
    limiter.requests = 2
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response1 = await client.get("/mcp")
        assert response1.status_code != 429
        response2 = await client.get("/mcp")
        assert response2.status_code != 429

        # Third should be blocked
        response3 = await client.get("/mcp")
        assert response3.status_code == 429
        assert response3.json() == {"error": "Merchant API rate limit exceeded."}


@pytest.mark.asyncio
async def test_health_not_rate_limited() -> None:
    transport = ASGITransport(app=app)
    limiter.requests = 0  # Block all /mcp
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_structured_logging(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="merchantop")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.get("/mcp")

    assert len(caplog.records) >= 1
    log_msg = caplog.records[0].message
    assert "MCP Request path=/mcp" in log_msg
    assert "status=" in log_msg
    assert "duration=" in log_msg
    # Ensure no secrets logged
    assert "consumer_key" not in log_msg.lower()


@pytest.mark.asyncio
async def test_rate_limit_window_expiration() -> None:
    limiter.requests = 1
    limiter.window_seconds = 1
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.get("/mcp")
        assert r1.status_code != 429
        r2 = await client.get("/mcp")
        assert r2.status_code == 429

        import asyncio

        await asyncio.sleep(1.1)

        r3 = await client.get("/mcp")
        assert r3.status_code != 429
