import os

import pytest

from app.clients.woocommerce import WooCommerceClient
from app.config import Settings, settings, validate_store_url
from app.exceptions import ConfigurationError
from app.services.orders import OrderService
from app.services.products import ProductService

_DUMMY_STORE_URL = "https://example.com"
_DUMMY_CONSUMER_KEY = "ck_test"
_DUMMY_CONSUMER_SECRET = "cs_test"


def resolve_live_settings(active_settings: Settings | None = None) -> Settings:
    """Validate that live WooCommerce staging settings are explicitly configured and non-dummy."""
    candidate = settings if active_settings is None else active_settings

    for secret_env in ("WOOCOMMERCE_CONSUMER_KEY", "WOOCOMMERCE_CONSUMER_SECRET"):
        if secret_env in candidate.secret_file_errors:
            raise ConfigurationError(candidate.secret_file_errors[secret_env])

    validate_store_url(candidate.woocommerce_store_url)

    store_url = candidate.woocommerce_store_url.strip().rstrip("/")
    consumer_key = candidate.woocommerce_consumer_key.strip()
    consumer_secret = candidate.woocommerce_consumer_secret.strip()

    if not consumer_key or not consumer_secret:
        raise ConfigurationError(
            "WooCommerce live staging credentials are not configured."
        )

    if (
        store_url == _DUMMY_STORE_URL
        or consumer_key == _DUMMY_CONSUMER_KEY
        or consumer_secret == _DUMMY_CONSUMER_SECRET
    ):
        raise ConfigurationError(
            "Live WooCommerce test refuses offline dummy credentials."
        )

    return candidate


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_woocommerce_read_only_contract() -> None:
    """Opt-in staging store verification; requires WOOCOMMERCE_LIVE_TEST=1 and real staging env."""
    if os.environ.get("WOOCOMMERCE_LIVE_TEST") != "1":
        pytest.skip("Set WOOCOMMERCE_LIVE_TEST=1 with staging credentials to run.")

    resolve_live_settings(settings)

    client = WooCommerceClient()
    try:
        orders = await OrderService(client).list_orders(page=1, per_page=5)
        products = await ProductService(client).list_products(page=1, per_page=5)
        low_stock = await ProductService(client).find_low_stock_products(threshold=5)
        assert orders.page == 1
        assert products.page == 1
        assert low_stock.scanned_pages <= 5
    finally:
        await client.close()
