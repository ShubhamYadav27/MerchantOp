import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from pydantic import Field, StrictInt

from app.clients.woocommerce import WooCommerceClient
from app.mcp.schemas import safe_error_message
from app.mcp.server import mcp_server
from app.services.orders import OrderService
from app.services.products import ProductService


@asynccontextmanager
async def get_order_service() -> AsyncGenerator[OrderService, None]:
    client = WooCommerceClient()
    try:
        yield OrderService(client=client)
    finally:
        await client.close()


@asynccontextmanager
async def get_product_service() -> AsyncGenerator[ProductService, None]:
    client = WooCommerceClient()
    try:
        yield ProductService(client=client)
    finally:
        await client.close()


@mcp_server.tool(
    name="list_orders",
    description="List read-only merchant orders with optional status and text search. Returns sanitized order summaries and pagination metadata. This tool cannot create, modify, or delete orders.",
)
async def list_orders(
    page: StrictInt = Field(default=1, ge=1, description="Page number to retrieve"),
    per_page: StrictInt = Field(default=10, ge=1, le=50, description="Items per page"),
    status: str | None = Field(
        default=None, description="Optional order status to filter by"
    ),
    search_query: str | None = Field(
        default=None, max_length=100, description="Optional text search query"
    ),
) -> str:
    try:
        async with get_order_service() as service:
            result = await service.list_orders(
                page=page, per_page=per_page, status=status, search=search_query
            )
            return result.model_dump_json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": safe_error_message(e)})


@mcp_server.tool(
    name="get_order",
    description="Retrieve one order by ID. Returns a normalized order object stripped of raw payment credentials or customer PII. This tool cannot modify orders.",
)
async def get_order(
    order_id: StrictInt = Field(
        ..., gt=0, description="The positive integer ID of the order"
    )
) -> str:
    try:
        async with get_order_service() as service:
            result = await service.get_order(order_id)
            return result.model_dump_json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": safe_error_message(e)})


@mcp_server.tool(
    name="search_products",
    description="Search merchant products. Returns lightweight product summaries without exposing arbitrary upstream metadata. Cannot modify products.",
)
async def search_products(
    query: str = Field(..., max_length=100, description="The search query string"),
    page: StrictInt = Field(default=1, ge=1, description="Page number to retrieve"),
    per_page: StrictInt = Field(default=10, ge=1, le=50, description="Items per page"),
) -> str:
    try:
        async with get_product_service() as service:
            result = await service.list_products(
                page=page, per_page=per_page, search=query
            )
            return result.model_dump_json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": safe_error_message(e)})


@mcp_server.tool(
    name="get_product",
    description="Retrieve one product by ID. Returns a normalized product object.",
)
async def get_product(
    product_id: StrictInt = Field(
        ..., gt=0, description="The positive integer ID of the product"
    )
) -> str:
    try:
        async with get_product_service() as service:
            result = await service.get_product(product_id)
            return result.model_dump_json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": safe_error_message(e)})


@mcp_server.tool(
    name="low_stock_products",
    description="Find products with inventory at or below a threshold. Automatically filters for items where stock is managed.",
)
async def low_stock_products(
    threshold: StrictInt = Field(
        ..., ge=0, le=10000, description="The numeric stock threshold (e.g. 5)"
    )
) -> str:
    try:
        async with get_product_service() as service:
            result = await service.find_low_stock_products(threshold=threshold)
            return result.model_dump_json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": safe_error_message(e)})
