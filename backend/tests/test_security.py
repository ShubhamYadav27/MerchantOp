import asyncio
import json
import logging
import uuid
from collections.abc import Generator

import pytest
import respx
from httpx import ASGITransport, AsyncClient
from starlette.types import Scope

from app.config import Settings, parse_trusted_proxies, settings
from app.main import app, create_app
from app.security.rate_limit import InMemoryRateLimiter, resolve_client_ip

MCP_HEADERS = {"Authorization": "Bearer test-mcp-key"}
API_HEADERS = {"X-Internal-API-Key": "test-internal-key"}


@pytest.fixture(autouse=True)
def reset_security_state(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    limiter: InMemoryRateLimiter = app.state.rate_limiter
    orig_requests = limiter.requests
    orig_window = limiter.window_seconds
    limiter._history.clear()
    monkeypatch.setattr(app.state, "settings", settings)
    yield
    limiter.requests = orig_requests
    limiter.window_seconds = orig_window
    limiter._history.clear()


@pytest.mark.asyncio
async def test_rate_limit_allows_under_limit() -> None:
    fresh_app = create_app()
    async with fresh_app.router.lifespan_context(fresh_app):
        transport = ASGITransport(app=fresh_app)
        async with AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            for _ in range(3):
                response = await client.get("/mcp", headers=MCP_HEADERS)
                assert response.status_code != 429


@pytest.mark.asyncio
async def test_rate_limit_blocks_over_limit_on_mcp_and_api() -> None:
    fresh_app = create_app()
    limiter: InMemoryRateLimiter = fresh_app.state.rate_limiter
    limiter.requests = 2
    async with fresh_app.router.lifespan_context(fresh_app):
        transport = ASGITransport(app=fresh_app)
        async with AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            r1 = await client.get("/mcp", headers=MCP_HEADERS)
            assert r1.status_code != 429
            r2 = await client.get("/api/orders/not-an-int", headers=API_HEADERS)
            assert r2.status_code == 422

            # Third request from same peer IP hits rate limit regardless of /mcp vs /api
            r3 = await client.get("/api/orders", headers=API_HEADERS)
            assert r3.status_code == 429
            assert r3.json() == {
                "error": "Rate limit exceeded",
                "code": "RATE_LIMIT_EXCEEDED",
            }
            assert int(r3.headers["Retry-After"]) >= 1
            assert "X-Request-ID" in r3.headers


@pytest.mark.asyncio
async def test_unauthenticated_flood_is_rate_limited_before_auth() -> None:
    limiter: InMemoryRateLimiter = app.state.rate_limiter
    limiter.requests = 2
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.post("/mcp")
        r2 = await client.get("/api/orders", headers={"X-Internal-API-Key": "wrong"})
        assert r1.status_code == 401
        assert r2.status_code == 401

        r3 = await client.post("/mcp")
        assert r3.status_code == 429
        assert "X-Request-ID" in r3.headers


@pytest.mark.asyncio
async def test_health_not_rate_limited_or_authenticated() -> None:
    limiter: InMemoryRateLimiter = app.state.rate_limiter
    limiter.requests = 0
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert "X-Request-ID" in response.headers

        # /ready is also exempt from auth and rate limiting (404 until Phase 2B implements route)
        ready_response = await client.get("/ready")
        assert ready_response.status_code not in (401, 429)


@pytest.mark.asyncio
async def test_rate_limit_window_expiration_and_stale_eviction() -> None:
    fresh_app = create_app()
    limiter: InMemoryRateLimiter = fresh_app.state.rate_limiter
    limiter.requests = 1
    limiter.window_seconds = 1
    async with fresh_app.router.lifespan_context(fresh_app):
        transport = ASGITransport(app=fresh_app)
        async with AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            r1 = await client.get("/mcp", headers=MCP_HEADERS)
            assert r1.status_code != 429
            r2 = await client.get("/mcp", headers=MCP_HEADERS)
            assert r2.status_code == 429

            # Add a separate stale IP bucket
            limiter.is_allowed("198.51.100.99")
            assert "198.51.100.99" in limiter._history

            await asyncio.sleep(1.1)

            r3 = await client.get("/mcp", headers=MCP_HEADERS)
            assert r3.status_code != 429
            # Sweep should have evicted expired bucket for 198.51.100.99
            assert "198.51.100.99" not in limiter._history


@pytest.mark.asyncio
async def test_correlation_id_generation_propagation_and_sanitization() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Missing -> valid UUIDv4
        r_missing = await client.get("/health")
        generated = r_missing.headers["X-Request-ID"]
        parsed = uuid.UUID(generated)
        assert parsed.version == 4

        # Valid inbound -> echoed back
        r_valid = await client.get(
            "/health", headers={"X-Request-ID": "trace-ABC_123.xyz"}
        )
        assert r_valid.headers["X-Request-ID"] == "trace-ABC_123.xyz"

        # Invalid inbound (disallowed chars / >64 chars) -> fresh UUIDv4
        r_bad = await client.get("/health", headers={"X-Request-ID": "bad id;drop"})
        assert r_bad.headers["X-Request-ID"] != "bad id;drop"
        assert uuid.UUID(r_bad.headers["X-Request-ID"]).version == 4

        r_long = await client.get("/health", headers={"X-Request-ID": "a" * 65})
        assert r_long.headers["X-Request-ID"] != "a" * 65
        assert uuid.UUID(r_long.headers["X-Request-ID"]).version == 4


@pytest.mark.asyncio
@respx.mock
async def test_structured_logging_and_secret_redaction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(json=[])
    caplog.set_level(logging.INFO, logger="merchantop")
    fresh_app = create_app()
    async with fresh_app.router.lifespan_context(fresh_app):
        transport = ASGITransport(app=fresh_app)
        async with AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            await client.get(
                "/mcp",
                headers={**MCP_HEADERS, "Cookie": "session=super-secret-cookie"},
            )
            await client.get(
                "/api/orders",
                headers={**API_HEADERS, "X-Request-ID": "req-api-001"},
            )

    assert len(caplog.records) >= 2
    mcp_log = caplog.records[0].message
    api_log = caplog.records[1].message

    assert "MCP Request path=/mcp" in mcp_log
    assert "status=" in mcp_log
    assert "duration=" in mcp_log
    parsed_mcp = json.loads(mcp_log)
    assert parsed_mcp["area"] == "MCP"
    assert parsed_mcp["path"] == "/mcp"

    parsed_api = json.loads(api_log)
    assert parsed_api["area"] == "API"
    assert parsed_api["path"] == "/api/orders"
    assert parsed_api["request_id"] == "req-api-001"
    assert parsed_api["status"] == 200

    combined_logs = "\n".join(r.message for r in caplog.records).lower()
    for forbidden in (
        "test-mcp-key",
        "test-internal-key",
        "ck_test",
        "cs_test",
        "super-secret-cookie",
        "authorization",
        "x-internal-api-key",
    ):
        assert forbidden not in combined_logs


@pytest.mark.asyncio
async def test_mcp_bearer_auth_fail_closed_and_rotation(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="merchantop")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Missing/wrong token fails 401 on canonical /mcp and trailing-slash /mcp/
        for target in ("/mcp", "/mcp/"):
            r_no_auth = await client.post(target)
            assert r_no_auth.status_code == 401
            assert r_no_auth.json() == {
                "error": "Unauthorized",
                "code": "UNAUTHORIZED",
            }
            assert r_no_auth.headers.get("WWW-Authenticate") == "Bearer"
            assert "X-Request-ID" in r_no_auth.headers

            # Mcp-Session-Id alone must never bypass Bearer verification
            r_session_only = await client.post(
                target, headers={"Mcp-Session-Id": "existing-session-id"}
            )
            assert r_session_only.status_code == 401
            assert r_session_only.json() == {
                "error": "Unauthorized",
                "code": "UNAUTHORIZED",
            }
            assert "X-Request-ID" in r_session_only.headers

            r_wrong = await client.post(
                target, headers={"Authorization": "Bearer wrong-token"}
            )
            assert r_wrong.status_code == 401
            assert r_wrong.json() == {
                "error": "Unauthorized",
                "code": "UNAUTHORIZED",
            }
            assert "X-Request-ID" in r_wrong.headers

        # Legacy /mcp/mcp double mount is completely gone -> 404
        r_legacy = await client.post("/mcp/mcp", headers=MCP_HEADERS)
        assert r_legacy.status_code == 404

        # Fail closed when configured keys are empty/unset
        monkeypatch.setattr(settings, "merchantop_mcp_api_key", "")
        monkeypatch.setattr(settings, "merchantop_mcp_api_key_secondary", "")
        r_unset = await client.post("/mcp", headers=MCP_HEADERS)
        assert r_unset.status_code == 401
        assert r_unset.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}
        assert "X-Request-ID" in r_unset.headers

    log_dump = "\n".join(r.message for r in caplog.records)
    assert "status=401" in log_dump
    assert "wrong-token" not in log_dump
    assert "test-mcp-key" not in log_dump


@pytest.mark.asyncio
@respx.mock
async def test_internal_api_auth_fail_closed_and_valid_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respx.get("https://example.com/wp-json/wc/v3/orders").respond(
        json=[{"id": 77, "status": "completed", "total": "15.00", "currency": "USD"}]
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_missing = await client.get("/api/orders")
        assert r_missing.status_code == 401
        assert r_missing.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}
        assert "X-Request-ID" in r_missing.headers

        r_wrong = await client.get(
            "/api/orders", headers={"X-Internal-API-Key": "wrong"}
        )
        assert r_wrong.status_code == 401
        assert r_wrong.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}
        assert "X-Request-ID" in r_wrong.headers

        r_valid = await client.get("/api/orders", headers=API_HEADERS)
        assert r_valid.status_code == 200
        assert r_valid.json()["items"][0]["id"] == 77
        assert "X-Request-ID" in r_valid.headers

        monkeypatch.setattr(settings, "merchantop_internal_api_key", "")
        r_unset = await client.get("/api/orders", headers=API_HEADERS)
        assert r_unset.status_code == 401
        assert r_unset.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}
        assert "X-Request-ID" in r_unset.headers


@pytest.mark.asyncio
async def test_concurrent_rate_limit_requests() -> None:
    limiter: InMemoryRateLimiter = app.state.rate_limiter
    limiter.requests = 3
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = await asyncio.gather(
            *[
                client.get("/api/orders/not-an-int", headers=API_HEADERS)
                for _ in range(10)
            ]
        )

    statuses = [r.status_code for r in responses]
    assert statuses.count(422) == 3
    assert statuses.count(429) == 7
    assert all("X-Request-ID" in r.headers for r in responses)


def _make_scope(peer_ip: str, xff: str | None = None) -> Scope:
    headers: list[tuple[bytes, bytes]] = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    return {
        "type": "http",
        "path": "/mcp",
        "method": "POST",
        "headers": headers,
        "client": (peer_ip, 12345),
    }


def test_trusted_proxy_policy_edge_cases() -> None:
    # 1. Default empty trusted proxies -> ignore XFF
    assert (
        resolve_client_ip(_make_scope("203.0.113.10", "1.2.3.4"), ()) == "203.0.113.10"
    )

    trusted = parse_trusted_proxies("10.0.0.0/8, 127.0.0.1/32")

    # 2. Untrusted peer -> ignore XFF
    assert (
        resolve_client_ip(_make_scope("198.51.100.5", "1.2.3.4"), trusted)
        == "198.51.100.5"
    )

    # 3. Trusted peer -> right-to-left strip trusted hops, select right-most untrusted
    assert (
        resolve_client_ip(
            _make_scope("10.0.0.5", "9.9.9.9, 198.51.100.42, 10.0.0.9"), trusted
        )
        == "198.51.100.42"
    )

    # 4. Malformed IP in XFF -> safe fallback to socket peer IP
    assert (
        resolve_client_ip(
            _make_scope("10.0.0.5", "198.51.100.42, not-an-ip, 10.0.0.9"), trusted
        )
        == "10.0.0.5"
    )

    # 5. All hops trusted -> safe fallback to socket peer IP
    assert (
        resolve_client_ip(_make_scope("10.0.0.5", "127.0.0.1, 10.0.0.9"), trusted)
        == "10.0.0.5"
    )

    # 6. Invalid CIDR config raises ValueError
    with pytest.raises(ValueError):
        Settings(merchantop_trusted_proxies="not-a-cidr")
