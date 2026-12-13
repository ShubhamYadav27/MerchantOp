from typing import Any

from pydantic import ValidationError

from app.clients.woocommerce import PaginationMeta, WooCommerceClient
from app.exceptions import InvalidResponseError
from app.models.orders import Order, OrderSummary
from app.models.pagination import PaginatedResponse


class OrderService:
    def __init__(self, client: WooCommerceClient):
        self.client = client

    def _normalize_order_summary(self, raw: Any) -> OrderSummary:
        if not isinstance(raw, dict):
            raise InvalidResponseError(
                "WooCommerce order summary payload must be an object."
            )

        raw_line_items = raw.get("line_items")
        if raw_line_items is None:
            line_items_list: list[Any] = []
        elif isinstance(raw_line_items, list):
            line_items_list = raw_line_items
        else:
            raise InvalidResponseError(
                "WooCommerce order line_items must be a list when present."
            )

        line_items_count = 0
        for item in line_items_list:
            if not isinstance(item, dict):
                raise InvalidResponseError(
                    "WooCommerce order line item must be an object."
                )
            qty = item.get("quantity", 0)
            if isinstance(qty, bool) or not isinstance(qty, int):
                raise InvalidResponseError(
                    "WooCommerce order line item quantity must be an integer."
                )
            line_items_count += qty

        order_id = raw.get("id")
        if isinstance(order_id, bool) or not isinstance(order_id, int):
            raise InvalidResponseError(
                "WooCommerce order summary id must be an integer."
            )

        try:
            return OrderSummary(
                id=order_id,
                status=raw.get("status", "unknown"),
                currency=raw.get("currency", "USD"),
                total=str(raw.get("total", "0.00")),
                date_created=raw.get("date_created"),
                line_items_count=line_items_count,
            )
        except (ValidationError, TypeError, ValueError) as exc:
            raise InvalidResponseError(
                "WooCommerce order summary failed schema validation."
            ) from exc

    def _normalize_order(self, raw: Any) -> Order:
        if not isinstance(raw, dict):
            raise InvalidResponseError("WooCommerce order payload must be an object.")
        try:
            return Order.model_validate(raw)
        except ValidationError as exc:
            raise InvalidResponseError(
                "WooCommerce order payload failed schema validation."
            ) from exc

    async def list_orders(
        self,
        page: int = 1,
        per_page: int = 10,
        status: str | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[OrderSummary]:
        raw_orders = await self.client.list_orders(
            page=page, per_page=per_page, status=status, search=search
        )

        if raw_orders is None:
            raw_orders = []
        elif not isinstance(raw_orders, list):
            raise InvalidResponseError(
                "WooCommerce orders response must be a JSON array."
            )

        summaries = [self._normalize_order_summary(o) for o in raw_orders]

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

    async def get_order(self, order_id: int) -> Order:
        raw_order = await self.client.get_order(order_id)
        return self._normalize_order(raw_order)
