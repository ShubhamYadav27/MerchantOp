import os

import pytest

from app.clients.woocommerce import WooCommerceClient
from app.services.orders import OrderService
from app.services.products import ProductService


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_woocommerce_read_only_contract() -> None:
    """Opt-in staging store verification; requires WOOCOMMERCE_LIVE_TEST=1 and real staging env."""
    if os.environ.get("WOOCOMMERCE_LIVE_TEST") != "1":
        pytest.skip("Set WOOCOMMERCE_LIVE_TEST=1 with staging credentials to run.")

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
