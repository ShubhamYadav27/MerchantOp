import asyncio
import base64
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import settings, validate_store_url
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

DEFAULT_HTTP_LIMITS = httpx.Limits(
    max_connections=20,
    max_keepalive_connections=10,
    keepalive_expiry=30.0,
)
MAX_RETRIES_CAP = 5
RETRY_AFTER_CAP_SECONDS = 10.0
BASE_BACKOFF_SECONDS = 0.5
MAX_BACKOFF_SECONDS = 8.0

_shared_http_client: httpx.AsyncClient | None = None


@dataclass(frozen=True)
class PaginationMeta:
    total_items: int | None = None
    total_pages: int | None = None


def build_wc_timeout(timeout_seconds: float | None = None) -> httpx.Timeout:
    read_timeout = float(
        settings.woocommerce_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    return httpx.Timeout(connect=5.0, read=read_timeout, write=5.0, pool=5.0)


def create_shared_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=build_wc_timeout(),
        limits=DEFAULT_HTTP_LIMITS,
        follow_redirects=False,
    )


def set_shared_http_client(client: httpx.AsyncClient | None) -> None:
    global _shared_http_client
    _shared_http_client = client


def get_shared_http_client() -> httpx.AsyncClient | None:
    return _shared_http_client


def _parse_non_negative_int_header(headers: httpx.Headers, name: str) -> int | None:
    raw = headers.get(name)
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parsed = int(cleaned)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _parse_retry_after(headers: httpx.Headers) -> float | None:
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        seconds = float(cleaned)
    except ValueError:
        return None
    if seconds < 0:
        return 0.0
    return min(seconds, RETRY_AFTER_CAP_SECONDS)


class WooCommerceClient:
    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        max_retries: int | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
    ) -> None:
        """
        Initializes the WooCommerce Read-Only Client.
        Credentials and base URL are pulled directly from settings.
        """
        self.base_url = validate_store_url(settings.woocommerce_store_url)

        for secret_env in ("WOOCOMMERCE_CONSUMER_KEY", "WOOCOMMERCE_CONSUMER_SECRET"):
            if secret_env in settings.secret_file_errors:
                raise ConfigurationError(settings.secret_file_errors[secret_env])

        if (
            not settings.woocommerce_consumer_key.strip()
            or not settings.woocommerce_consumer_secret.strip()
        ):
            raise ConfigurationError("WooCommerce credentials are not configured.")

        # Prepare Basic Auth header
        auth_string = f"{settings.woocommerce_consumer_key}:{settings.woocommerce_consumer_secret}"
        encoded_auth = base64.b64encode(auth_string.encode("utf-8")).decode("utf-8")
        self.headers = {
            "Authorization": f"Basic {encoded_auth}",
            "Accept": "application/json",
            "User-Agent": "MerchantOp-MCP-Connector/1.0",
        }
        self.timeout = build_wc_timeout()
        configured_retries = (
            settings.woocommerce_max_retries if max_retries is None else max_retries
        )
        self.max_retries = max(0, min(configured_retries, MAX_RETRIES_CAP))
        self._sleep_fn = sleep_fn
        self._jitter_fn = jitter_fn
        self._client = client
        self._owns_client = False
        self.last_pagination = PaginationMeta()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                limits=DEFAULT_HTTP_LIMITS,
                follow_redirects=False,
            )
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client:
            await self._client.aclose()
            self._client = None

    def _backoff_delay(self, attempt: int) -> float:
        base = BASE_BACKOFF_SECONDS * (2**attempt)
        jitter = self._jitter_fn(0.0, 0.25)
        return float(min(base + max(0.0, jitter), MAX_BACKOFF_SECONDS))

    async def _request(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> Any:
        """
        Internal request dispatcher enforcing read-only constraint and bounded GET retries.
        """
        self.last_pagination = PaginationMeta()

        if method.upper() != "GET":
            raise ValueError(
                "WooCommerceClient is strictly read-only. Only GET is allowed."
            )

        # Ensure path does not contain arbitrary domains or traversal
        stripped_path = path.strip()
        if (
            not stripped_path
            or stripped_path.startswith(("http://", "https://", "http", "//"))
            or ".." in stripped_path.split("/")
            or any(ch in stripped_path for ch in ("?", "#", "@"))
        ):
            raise ValueError(
                "Arbitrary URLs are not allowed. Provide relative paths only."
            )

        client = await self._get_client()
        url = f"{self.base_url}/{stripped_path.lstrip('/')}"
        total_attempts = 1 + self.max_retries

        for attempt in range(total_attempts):
            is_last_attempt = attempt == total_attempts - 1
            try:
                response = await client.request(
                    method="GET",
                    url=url,
                    headers=self.headers,
                    params=params,
                    follow_redirects=False,
                )
            except httpx.TimeoutException as e:
                if is_last_attempt:
                    raise TimeoutError("Request to WooCommerce timed out.") from e
                await self._sleep_fn(self._backoff_delay(attempt))
                continue
            except httpx.RequestError as e:
                if is_last_attempt:
                    raise ConnectionError(
                        "Failed to connect to WooCommerce API."
                    ) from e
                await self._sleep_fn(self._backoff_delay(attempt))
                continue

            if response.is_success:
                try:
                    data = response.json()
                except ValueError as e:
                    raise InvalidResponseError(
                        "WooCommerce API returned invalid JSON."
                    ) from e

                self.last_pagination = PaginationMeta(
                    total_items=_parse_non_negative_int_header(
                        response.headers, "X-WP-Total"
                    ),
                    total_pages=_parse_non_negative_int_header(
                        response.headers, "X-WP-TotalPages"
                    ),
                )
                return data

            status = response.status_code
            if 300 <= status < 400:
                raise ConfigurationError(
                    "WooCommerce store URL returned an HTTP redirect. Configure the canonical store URL directly."
                )
            if status == 401:
                raise AuthenticationError("Authentication failed with WooCommerce.")
            if status == 403:
                raise AuthorizationError("Authorization failed with WooCommerce.")
            if status == 404:
                raise NotFoundError(
                    "The requested resource was not found on WooCommerce."
                )
            if status == 429:
                if is_last_attempt:
                    raise RateLimitError("Rate limit exceeded on WooCommerce.")
                retry_after = _parse_retry_after(response.headers)
                delay = (
                    retry_after
                    if retry_after is not None
                    else self._backoff_delay(attempt)
                )
                await self._sleep_fn(delay)
                continue
            if status >= 500:
                if is_last_attempt:
                    raise UpstreamServerError(
                        "WooCommerce encountered an internal server error."
                    )
                await self._sleep_fn(self._backoff_delay(attempt))
                continue

            raise UpstreamServerError(
                f"WooCommerce API returned an unexpected status code: {status}"
            )

        raise UpstreamServerError("WooCommerce request exhausted retry attempts.")

    async def list_orders(
        self,
        page: int = 1,
        per_page: int = 10,
        status: str | None = None,
        search: str | None = None,
    ) -> Any:
        if page < 1 or per_page < 1:
            raise ValueError("Pagination parameters must be positive integers.")
        per_page = min(per_page, 50)

        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if status:
            params["status"] = status
        if search:
            params["search"] = search

        return await self._request("GET", "orders", params=params)

    async def get_order(self, order_id: int) -> Any:
        if order_id < 1:
            raise ValueError("order_id must be a positive integer.")
        return await self._request("GET", f"orders/{order_id}")

    async def list_products(
        self,
        page: int = 1,
        per_page: int = 10,
        search: str | None = None,
        stock_status: str | None = None,
    ) -> Any:
        if page < 1 or per_page < 1:
            raise ValueError("Pagination parameters must be positive integers.")
        per_page = min(per_page, 50)

        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if search:
            params["search"] = search
        if stock_status:
            params["stock_status"] = stock_status

        return await self._request("GET", "products", params=params)

    async def get_product(self, product_id: int) -> Any:
        if product_id < 1:
            raise ValueError("product_id must be a positive integer.")
        return await self._request("GET", f"products/{product_id}")
