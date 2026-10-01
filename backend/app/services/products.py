from typing import Any

from app.clients.woocommerce import WooCommerceClient
from app.models.pagination import PaginatedResponse
from app.models.products import Product, ProductSummary


class ProductService:
    def __init__(self, client: WooCommerceClient):
        self.client = client

    def _normalize_product_summary(self, raw: dict[str, Any]) -> ProductSummary:
        return ProductSummary(
            id=raw.get("id", 0),
            name=raw.get("name", ""),
            sku=raw.get("sku", ""),
            price=str(raw.get("price", "0.00")),
            stock_status=raw.get("stock_status", "instock"),
            stock_quantity=raw.get("stock_quantity"),
            status=raw.get("status", "publish"),
        )

    def _normalize_product(self, raw: dict[str, Any]) -> Product:
        return Product(
            id=raw.get("id", 0),
            name=raw.get("name", ""),
            sku=raw.get("sku", ""),
            price=str(raw.get("price", "0.00")),
            regular_price=str(raw.get("regular_price", "0.00")),
            sale_price=str(raw.get("sale_price", "")),
            manage_stock=bool(raw.get("manage_stock", False)),
            stock_status=raw.get("stock_status", "instock"),
            stock_quantity=raw.get("stock_quantity"),
            status=raw.get("status", "publish"),
            date_created=raw.get("date_created"),
            date_modified=raw.get("date_modified"),
        )

    async def list_products(
        self,
        page: int = 1,
        per_page: int = 10,
        search: str | None = None,
        stock_status: str | None = None,
    ) -> PaginatedResponse[ProductSummary]:
        raw_products = await self.client.list_products(
            page=page, per_page=per_page, search=search, stock_status=stock_status
        )

        if not isinstance(raw_products, list):
            raw_products = []

        summaries = [self._normalize_product_summary(p) for p in raw_products]

        return PaginatedResponse(items=summaries, page=page, per_page=per_page)

    async def get_product(self, product_id: int) -> Product:
        raw_product = await self.client.get_product(product_id)
        return self._normalize_product(raw_product)

    async def find_low_stock_products(
        self, threshold: int, page: int = 1, per_page: int = 50
    ) -> PaginatedResponse[ProductSummary]:
        """
        Retrieves products where stock is managed, numeric, and at or below the threshold.
        """
        # We request products.
        # WooCommerce API doesn't directly filter by a quantity threshold in v3 unless using advanced filters.
        # So we request a batch and filter internally. We might need to fetch multiple pages if we were exhaustive,
        # but for this constrained environment we will request per_page items and filter them.
        # Alternatively, we could request `stock_status=instock` or similar, but let's just fetch and filter.

        raw_products = await self.client.list_products(page=page, per_page=per_page)

        if not isinstance(raw_products, list):
            raw_products = []

        low_stock_items: list[ProductSummary] = []
        for raw in raw_products:
            manage_stock = bool(raw.get("manage_stock", False))
            stock_quantity = raw.get("stock_quantity")

            if manage_stock and stock_quantity is not None:
                try:
                    qty = int(stock_quantity)
                    if qty <= threshold:
                        low_stock_items.append(self._normalize_product_summary(raw))
                except (ValueError, TypeError):
                    continue

        return PaginatedResponse(items=low_stock_items, page=page, per_page=per_page)
