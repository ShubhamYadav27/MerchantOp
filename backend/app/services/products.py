import math
from typing import Any

from pydantic import ValidationError

from app.clients.woocommerce import PaginationMeta, WooCommerceClient
from app.exceptions import InvalidResponseError
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary

MAX_LOW_STOCK_PAGES = 5
LOW_STOCK_PAGE_SIZE = 50
MAX_LOW_STOCK_THRESHOLD = 100


def _parse_stock_quantity(value: Any) -> int | float | None:
    """Parse stock quantity as a finite int or float, rejecting booleans and non-finite/non-numeric values."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return int(cleaned)
        except ValueError:
            try:
                parsed = float(cleaned)
            except ValueError:
                return None
            return parsed if math.isfinite(parsed) else None
    return None


class ProductService:
    def __init__(self, client: WooCommerceClient):
        self.client = client

    def _normalize_product_summary(self, raw: Any) -> ProductSummary:
        if not isinstance(raw, dict):
            raise InvalidResponseError(
                "WooCommerce product summary payload must be an object."
            )
        product_id = raw.get("id")
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise InvalidResponseError(
                "WooCommerce product summary id must be an integer."
            )
        try:
            return ProductSummary(
                id=product_id,
                name=raw.get("name", ""),
                sku=raw.get("sku", ""),
                price=str(raw.get("price", "0.00")),
                stock_status=raw.get("stock_status", "instock"),
                stock_quantity=_parse_stock_quantity(raw.get("stock_quantity")),
                status=raw.get("status", "publish"),
            )
        except (ValidationError, TypeError, ValueError) as exc:
            raise InvalidResponseError(
                "WooCommerce product summary failed schema validation."
            ) from exc

    def _normalize_product(self, raw: Any) -> Product:
        if not isinstance(raw, dict):
            raise InvalidResponseError("WooCommerce product payload must be an object.")
        product_id = raw.get("id")
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise InvalidResponseError("WooCommerce product id must be an integer.")
        try:
            return Product(
                id=product_id,
                name=raw.get("name", ""),
                sku=raw.get("sku", ""),
                price=str(raw.get("price", "0.00")),
                regular_price=str(raw.get("regular_price", "0.00")),
                sale_price=str(raw.get("sale_price", "")),
                manage_stock=bool(raw.get("manage_stock", False)),
                stock_status=raw.get("stock_status", "instock"),
                stock_quantity=_parse_stock_quantity(raw.get("stock_quantity")),
                status=raw.get("status", "publish"),
                date_created=raw.get("date_created"),
                date_modified=raw.get("date_modified"),
            )
        except (ValidationError, TypeError, ValueError) as exc:
            raise InvalidResponseError(
                "WooCommerce product payload failed schema validation."
            ) from exc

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

        if raw_products is None:
            raw_products = []
        elif not isinstance(raw_products, list):
            raise InvalidResponseError(
                "WooCommerce products response must be a JSON array."
            )

        summaries = [self._normalize_product_summary(p) for p in raw_products]

        meta = getattr(self.client, "last_pagination", None)
        total_items = meta.total_items if isinstance(meta, PaginationMeta) else None
        total_pages = meta.total_pages if isinstance(meta, PaginationMeta) else None

        return PaginatedResponse(
            items=summaries,
            page=page,
            per_page=per_page,
            total_items=total_items,
            total_pages=total_pages,
        )

    async def get_product(self, product_id: int) -> Product:
        raw_product = await self.client.get_product(product_id)
        return self._normalize_product(raw_product)

    async def find_low_stock_products(
        self,
        threshold: int = 5,
        page: int = 1,
        per_page: int = LOW_STOCK_PAGE_SIZE,
    ) -> LowStockResponse[ProductSummary]:
        """
        Scan up to 5 pages (max 250 top-level products) and return managed items
        with finite numeric stock_quantity <= threshold.
        """
        if (
            isinstance(threshold, bool)
            or threshold < 0
            or threshold > MAX_LOW_STOCK_THRESHOLD
        ):
            raise ValueError(
                f"threshold must be an integer between 0 and {MAX_LOW_STOCK_THRESHOLD}."
            )
        if page < 1 or per_page < 1:
            raise ValueError("Pagination parameters must be positive integers.")

        effective_per_page = min(per_page, LOW_STOCK_PAGE_SIZE)
        low_stock_items: list[ProductSummary] = []
        scanned_items = 0
        scanned_pages = 0
        last_page_len = 0
        last_scanned_page = page - 1
        catalog_total_items: int | None = None
        catalog_total_pages: int | None = None

        for offset in range(MAX_LOW_STOCK_PAGES):
            current_page = page + offset
            raw_products = await self.client.list_products(
                page=current_page, per_page=effective_per_page
            )

            meta = getattr(self.client, "last_pagination", None)
            if isinstance(meta, PaginationMeta):
                if meta.total_items is not None:
                    catalog_total_items = meta.total_items
                if meta.total_pages is not None:
                    catalog_total_pages = meta.total_pages

            if raw_products is None:
                raw_products = []
            elif not isinstance(raw_products, list):
                raise InvalidResponseError(
                    "WooCommerce products response must be a JSON array."
                )

            scanned_pages += 1
            last_scanned_page = current_page
            last_page_len = len(raw_products)

            if last_page_len == 0:
                break

            scanned_items += last_page_len

            for raw in raw_products:
                if not isinstance(raw, dict):
                    raise InvalidResponseError(
                        "WooCommerce product item must be an object."
                    )

                # Variation-only stock is explicitly outside this top-level scan's scope
                if raw.get("type") == "variation":
                    continue

                manage_stock = raw.get("manage_stock") is True
                qty = _parse_stock_quantity(raw.get("stock_quantity"))

                if manage_stock and qty is not None and qty <= threshold:
                    low_stock_items.append(self._normalize_product_summary(raw))

            if (
                catalog_total_pages is not None
                and catalog_total_pages >= 1
                and current_page >= catalog_total_pages
            ):
                break

            if last_page_len < effective_per_page:
                break

        if catalog_total_pages is not None and catalog_total_pages >= 1:
            truncated = last_scanned_page < catalog_total_pages
        elif catalog_total_items is not None:
            prior_items = (page - 1) * effective_per_page
            truncated = (prior_items + scanned_items) < catalog_total_items
        else:
            truncated = (
                scanned_pages == MAX_LOW_STOCK_PAGES
                and last_page_len == effective_per_page
            )

        return LowStockResponse(
            items=low_stock_items,
            page=page,
            per_page=effective_per_page,
            total_items=catalog_total_items,
            total_pages=catalog_total_pages,
            scanned_items=scanned_items,
            scanned_pages=scanned_pages,
            truncated=truncated,
        )
