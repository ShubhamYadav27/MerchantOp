import json
import logging

import httpx
import pytest
import respx
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.router import get_order_service
from app.config import settings
from app.main import app

API_HEADERS = {"X-Internal-API-Key": "test-internal-key"}


@pytest.fixture(autouse=True)
def fast_no_retry_and_clean_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "woocommerce_max_retries", 0)
    app.state.rate_limiter._history.clear()


@pytest.mark.asyncio
@respx.mock
async def test_upstream_error_mappings_distinct_from_merchantop_auth(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="merchantop")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. MerchantOp internal auth failure -> 401 UNAUTHORIZED
        r_client_auth = await client.get("/api/orders")
        assert r_client_auth.status_code == 401
        assert r_client_auth.json() == {"error": "Unauthorized", "code": "UNAUTHORIZED"}

        # 2. WooCommerce upstream 401 -> 502 UPSTREAM_AUTH_FAILED
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            return_value=httpx.Response(
                401,
                json={"message": "Consumer key ck_secret_leak invalid"},
            )
        )
        r_wc_401 = await client.get(
            "/api/orders",
            headers={**API_HEADERS, "X-Request-ID": "err-wc-401"},
        )
        assert r_wc_401.status_code == 502
        assert r_wc_401.json() == {
            "code": "UPSTREAM_AUTH_FAILED",
            "message": "Merchant API authentication failed.",
            "request_id": "err-wc-401",
        }
        assert r_wc_401.headers["X-Request-ID"] == "err-wc-401"
        assert "ck_secret_leak" not in r_wc_401.text

        # 3. WooCommerce upstream 403 -> 502 UPSTREAM_ACCESS_DENIED
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            return_value=httpx.Response(403, text="Forbidden by WordPress WAF")
        )
        r_wc_403 = await client.get(
            "/api/orders",
            headers={**API_HEADERS, "X-Request-ID": "err-wc-403"},
        )
        assert r_wc_403.status_code == 502
        assert r_wc_403.json() == {
            "code": "UPSTREAM_ACCESS_DENIED",
            "message": "Merchant API access is forbidden.",
            "request_id": "err-wc-403",
        }
        assert "WordPress WAF" not in r_wc_403.text

        # 4. Upstream 429 -> 429 UPSTREAM_RATE_LIMIT
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            return_value=httpx.Response(429)
        )
        r_wc_429 = await client.get("/api/orders", headers=API_HEADERS)
        assert r_wc_429.status_code == 429
        assert r_wc_429.json()["code"] == "UPSTREAM_RATE_LIMIT"
        assert r_wc_429.json()["request_id"] == r_wc_429.headers["X-Request-ID"]

        # 5. Upstream timeout -> 504 UPSTREAM_TIMEOUT
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            side_effect=httpx.TimeoutException("timed out at https://example.com")
        )
        r_wc_timeout = await client.get("/api/orders", headers=API_HEADERS)
        assert r_wc_timeout.status_code == 504
        assert r_wc_timeout.json()["code"] == "UPSTREAM_TIMEOUT"
        assert r_wc_timeout.json()["request_id"]

        # 6. Upstream 3xx redirect -> 503 CONFIGURATION_ERROR
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            return_value=httpx.Response(301, headers={"Location": "https://other.site"})
        )
        r_wc_301 = await client.get("/api/orders", headers=API_HEADERS)
        assert r_wc_301.status_code == 503
        assert r_wc_301.json()["code"] == "CONFIGURATION_ERROR"
        assert "other.site" not in r_wc_301.text

        # 7. Invalid JSON -> 502 INVALID_UPSTREAM_RESPONSE
        respx.get("https://example.com/wp-json/wc/v3/orders").mock(
            return_value=httpx.Response(200, content=b"<html>bad</html>")
        )
        r_bad_json = await client.get("/api/orders", headers=API_HEADERS)
        assert r_bad_json.status_code == 502
        assert r_bad_json.json()["code"] == "INVALID_UPSTREAM_RESPONSE"

        # 8. Invalid client input -> 422 VALIDATION_ERROR
        r_422 = await client.get(
            "/api/products/low-stock?threshold=101", headers=API_HEADERS
        )
        assert r_422.status_code == 422
        body_422 = r_422.json()
        assert body_422["code"] == "VALIDATION_ERROR"
        assert body_422["request_id"] == r_422.headers["X-Request-ID"]

    logs_text = "\n".join(r.message for r in caplog.records)
    for forbidden in ("ck_test", "cs_test", "test-internal-key", "ck_secret_leak"):
        assert forbidden not in logs_text


@pytest.mark.asyncio
@respx.mock
async def test_api_payload_validation_and_malformed_models() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Malformed order payload (Pydantic ValidationError converted to InvalidResponseError -> 502)
        respx.get("https://example.com/wp-json/wc/v3/orders/10").mock(
            return_value=httpx.Response(200, json={"status": "processing"})
        )
        r_bad_order = await client.get("/api/orders/10", headers=API_HEADERS)
        assert r_bad_order.status_code == 502
        assert r_bad_order.json()["code"] == "INVALID_UPSTREAM_RESPONSE"

        # Malformed product payload (wrong type)
        respx.get("https://example.com/wp-json/wc/v3/products/10").mock(
            return_value=httpx.Response(200, json={"id": "not-an-int"})
        )
        r_bad_product = await client.get("/api/products/10", headers=API_HEADERS)
        assert r_bad_product.status_code == 502
        assert r_bad_product.json()["code"] == "INVALID_UPSTREAM_RESPONSE"


@pytest.mark.asyncio
async def test_merchantop_403_and_sanitized_500_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="merchantop")

    async def raise_forbidden() -> None:
        raise HTTPException(status_code=403, detail="Access forbidden.")

    async def raise_unexpected() -> None:
        raise RuntimeError("INTERNAL SECRET: ck_live_do_not_leak /etc/passwd")

    transport = ASGITransport(app=app)
    try:
        app.dependency_overrides[get_order_service] = raise_forbidden
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_403 = await client.get(
                "/api/orders",
                headers={**API_HEADERS, "X-Request-ID": "authz-403-check"},
            )
            assert r_403.status_code == 403
            assert r_403.json() == {
                "code": "FORBIDDEN",
                "message": "Access forbidden.",
                "request_id": "authz-403-check",
            }

        app.dependency_overrides[get_order_service] = raise_unexpected
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_500 = await client.get(
                "/api/orders",
                headers={**API_HEADERS, "X-Request-ID": "err-500-check"},
            )
            assert r_500.status_code == 500
            assert r_500.json() == {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected internal error occurred.",
                "request_id": "err-500-check",
            }
            assert "ck_live_do_not_leak" not in r_500.text
            assert "/etc/passwd" not in r_500.text
            assert "Traceback" not in r_500.text
    finally:
        app.dependency_overrides.clear()

    log_dump = "\n".join(r.message for r in caplog.records)
    assert "ck_live_do_not_leak" not in log_dump
    assert "/etc/passwd" not in log_dump
    # Ensure structured error JSON logs remained valid JSON
    for rec in caplog.records:
        json.loads(rec.message)
