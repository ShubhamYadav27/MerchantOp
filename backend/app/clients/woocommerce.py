import base64
from typing import Any

import httpx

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


class WooCommerceClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        """
        Initializes the WooCommerce Read-Only Client.
        Credentials and base URL are pulled directly from settings.
        """
        self.base_url = settings.normalized_store_url
        if not self.base_url:
            raise ConfigurationError("WooCommerce store URL is not configured.")

        is_localhost = self.base_url.startswith(
            "http://localhost"
        ) or self.base_url.startswith("http://127.0.0.1")
        if not self.base_url.startswith("https://") and not is_localhost:
            raise ConfigurationError(
                "WooCommerce store URL must use HTTPS in production, or localhost for development."
            )

        if (
            not settings.woocommerce_consumer_key
            or not settings.woocommerce_consumer_secret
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
        self.timeout = httpx.Timeout(settings.woocommerce_timeout_seconds)
        self._client = client
        self._owns_client = False

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client:
            await self._client.aclose()
            self._client = None

    async def _request(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> Any:
        """
        Internal request dispatcher enforcing read-only constraint.
        """
        if method.upper() != "GET":
            raise ValueError(
                "WooCommerceClient is strictly read-only. Only GET is allowed."
            )

        # Ensure path does not contain arbitrary domains
        if path.startswith("http"):
            raise ValueError(
                "Arbitrary URLs are not allowed. Provide relative paths only."
            )

        client = await self._get_client()
        url = f"{self.base_url}/{path.lstrip('/')}"

        try:
            response = await client.request(
                method=method,
                url=url,
                headers=self.headers,
                params=params,
                follow_redirects=False,
            )
        except httpx.TimeoutException as e:
            raise TimeoutError("Request to WooCommerce timed out.") from e
        except httpx.RequestError as e:
            raise ConnectionError("Failed to connect to WooCommerce API.") from e

        if response.is_success:
            try:
                return response.json()
            except ValueError:
                raise InvalidResponseError("WooCommerce API returned invalid JSON.")

        # Handle errors
        status = response.status_code
        if status == 401:
            raise AuthenticationError("Authentication failed with WooCommerce.")
        elif status == 403:
            raise AuthorizationError("Authorization failed with WooCommerce.")
        elif status == 404:
            raise NotFoundError("The requested resource was not found on WooCommerce.")
        elif status == 429:
            raise RateLimitError("Rate limit exceeded on WooCommerce.")
        elif status >= 500:
            raise UpstreamServerError(
                "WooCommerce encountered an internal server error."
            )
        else:
            raise UpstreamServerError(
                f"WooCommerce API returned an unexpected status code: {status}"
            )

    async def list_orders(
        self,
        page: int = 1,
        per_page: int = 10,
        status: str | None = None,
        search: str | None = None,
    ) -> Any:
        per_page = min(per_page, 50)

        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if status:
            params["status"] = status
        if search:
            params["search"] = search

        return await self._request("GET", "orders", params=params)

    async def get_order(self, order_id: int) -> Any:
        return await self._request("GET", f"orders/{order_id}")

    async def list_products(
        self,
        page: int = 1,
        per_page: int = 10,
        search: str | None = None,
        stock_status: str | None = None,
    ) -> Any:
        per_page = min(per_page, 50)

        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if search:
            params["search"] = search
        if stock_status:
            params["stock_status"] = stock_status

        return await self._request("GET", "products", params=params)

    async def get_product(self, product_id: int) -> Any:
        return await self._request("GET", f"products/{product_id}")
