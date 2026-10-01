from typing import Any

from app.clients.woocommerce import WooCommerceClient
from app.models.orders import Order, OrderSummary
from app.models.pagination import PaginatedResponse


class OrderService:
    def __init__(self, client: WooCommerceClient):
        self.client = client

    def _normalize_order_summary(self, raw: dict[str, Any]) -> OrderSummary:
        # Extract basic line item count if not directly provided
        line_items = raw.get("line_items", [])
        line_items_count = sum(item.get("quantity", 0) for item in line_items)

        return OrderSummary(
            id=raw.get("id", 0),
            status=raw.get("status", "unknown"),
            currency=raw.get("currency", "USD"),
            total=str(raw.get("total", "0.00")),
            date_created=raw.get("date_created"),
            line_items_count=line_items_count,
        )

    def _normalize_order(self, raw: dict[str, Any]) -> Order:
        return Order.model_validate(raw)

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

        # Ensure it's a list
        if not isinstance(raw_orders, list):
            raw_orders = []

        summaries = [self._normalize_order_summary(o) for o in raw_orders]

        return PaginatedResponse(items=summaries, page=page, per_page=per_page)

    async def get_order(self, order_id: int) -> Order:
        raw_order = await self.client.get_order(order_id)
        return self._normalize_order(raw_order)
