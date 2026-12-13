from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BeforeValidator, Field, StrictInt, StrictStr

from app.clients.woocommerce import WooCommerceClient, get_shared_http_client
from app.mcp.schemas import safe_error_message
from app.mcp.server import mcp_server
from app.models.orders import Order, OrderSummary
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary
from app.services.orders import OrderService
from app.services.products import ProductService

READ_ONLY_TOOL_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def _strip_if_str(value: object) -> object:
    if isinstance(value, str):
        return value.strip()
    return value


NonEmptySearchStr = Annotated[
    StrictStr,
    BeforeValidator(_strip_if_str),
    Field(min_length=1, max_length=100),
]
OrderStatusStr = Annotated[
    StrictStr,
    BeforeValidator(_strip_if_str),
    Field(min_length=1, max_length=50, pattern=r"^[a-z0-9_-]+$"),
]


@asynccontextmanager
async def get_order_service() -> AsyncGenerator[OrderService, None]:
    client = WooCommerceClient(client=get_shared_http_client())
    try:
        yield OrderService(client=client)
    finally:
        await client.close()


@asynccontextmanager
async def get_product_service() -> AsyncGenerator[ProductService, None]:
    client = WooCommerceClient(client=get_shared_http_client())
    try:
        yield ProductService(client=client)
    finally:
        await client.close()


@mcp_server.tool(
    name="list_orders",
    description=(
        "List read-only merchant orders with optional status and search filters. "
        "Returns sanitized order summaries and pagination metadata. "
        "This tool cannot create, modify, or delete orders."
    ),
    annotations=READ_ONLY_TOOL_ANNOTATIONS,
)
async def list_orders(
    page: StrictInt = Field(
        default=1, ge=1, description="1-based page number to retrieve"
    ),
    per_page: StrictInt = Field(
        default=10, ge=1, le=50, description="Items per page (1-50)"
    ),
    status: OrderStatusStr | None = Field(
        default=None,
        description="Optional WooCommerce order status (lowercase alphanumeric, '_' or '-')",
    ),
    search: NonEmptySearchStr | None = Field(
        default=None, description="Optional non-empty text search filter"
    ),
) -> PaginatedResponse[OrderSummary]:
    try:
        async with get_order_service() as service:
            return await service.list_orders(
                page=page, per_page=per_page, status=status, search=search
            )
    except Exception as exc:
        raise ToolError(safe_error_message(exc)) from exc


@mcp_server.tool(
    name="get_order",
    description=(
        "Retrieve one order by ID. Returns a normalized order object stripped of "
        "raw payment credentials or customer PII. This tool cannot modify orders."
    ),
    annotations=READ_ONLY_TOOL_ANNOTATIONS,
)
async def get_order(
    order_id: StrictInt = Field(
        ..., gt=0, description="The positive integer ID of the order"
    )
) -> Order:
    try:
        async with get_order_service() as service:
            return await service.get_order(order_id)
    except Exception as exc:
        raise ToolError(safe_error_message(exc)) from exc


@mcp_server.tool(
    name="search_products",
    description=(
        "Search or list merchant products with optional text filtering and pagination. "
        "Returns lightweight product summaries without exposing arbitrary upstream metadata. "
        "Cannot modify products."
    ),
    annotations=READ_ONLY_TOOL_ANNOTATIONS,
)
async def search_products(
    search: NonEmptySearchStr | None = Field(
        default=None, description="Optional non-empty product search filter"
    ),
    page: StrictInt = Field(
        default=1, ge=1, description="1-based page number to retrieve"
    ),
    per_page: StrictInt = Field(
        default=10, ge=1, le=50, description="Items per page (1-50)"
    ),
) -> PaginatedResponse[ProductSummary]:
    try:
        async with get_product_service() as service:
            return await service.list_products(
                page=page, per_page=per_page, search=search
            )
    except Exception as exc:
        raise ToolError(safe_error_message(exc)) from exc


@mcp_server.tool(
    name="get_product",
    description=(
        "Retrieve one product by ID. Returns a normalized read-only product object."
    ),
    annotations=READ_ONLY_TOOL_ANNOTATIONS,
)
async def get_product(
    product_id: StrictInt = Field(
        ..., gt=0, description="The positive integer ID of the product"
    )
) -> Product:
    try:
        async with get_product_service() as service:
            return await service.get_product(product_id)
    except Exception as exc:
        raise ToolError(safe_error_message(exc)) from exc


@mcp_server.tool(
    name="low_stock_products",
    description=(
        "Find managed-stock products with finite numeric inventory at or below a threshold. "
        "Scans up to 5 pages (250 top-level products) and reports scan/truncation metadata."
    ),
    annotations=READ_ONLY_TOOL_ANNOTATIONS,
)
async def low_stock_products(
    threshold: StrictInt = Field(
        default=5, ge=0, le=100, description="Inclusive low-stock threshold (0-100)"
    )
) -> LowStockResponse[ProductSummary]:
    try:
        async with get_product_service() as service:
            return await service.find_low_stock_products(threshold=threshold)
    except Exception as exc:
        raise ToolError(safe_error_message(exc)) from exc
