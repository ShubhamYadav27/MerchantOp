from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request

from app.clients.woocommerce import WooCommerceClient
from app.models.orders import Order, OrderSummary
from app.models.pagination import LowStockResponse, PaginatedResponse
from app.models.products import Product, ProductSummary
from app.services.orders import OrderService
from app.services.products import ProductService

router = APIRouter(prefix="/api")


async def get_wc_client(request: Request) -> AsyncGenerator[WooCommerceClient, None]:
    shared_client = getattr(request.app.state, "wc_http_client", None)
    client = WooCommerceClient(client=shared_client)
    try:
        yield client
    finally:
        await client.close()


def get_order_service(
    client: Annotated[WooCommerceClient, Depends(get_wc_client)],
) -> OrderService:
    return OrderService(client=client)


def get_product_service(
    client: Annotated[WooCommerceClient, Depends(get_wc_client)],
) -> ProductService:
    return ProductService(client=client)


@router.get("/orders", response_model=PaginatedResponse[OrderSummary])
async def list_orders(
    service: Annotated[OrderService, Depends(get_order_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=50)] = 10,
    status: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[OrderSummary]:
    return await service.list_orders(
        page=page, per_page=per_page, status=status, search=search
    )


@router.get("/orders/{order_id}", response_model=Order)
async def get_order(
    order_id: Annotated[int, Path(gt=0)],
    service: Annotated[OrderService, Depends(get_order_service)],
) -> Order:
    return await service.get_order(order_id)


@router.get("/products", response_model=PaginatedResponse[ProductSummary])
async def search_products(
    service: Annotated[ProductService, Depends(get_product_service)],
    query: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=50)] = 10,
) -> PaginatedResponse[ProductSummary]:
    return await service.list_products(search=query, page=page, per_page=per_page)


@router.get("/products/low-stock", response_model=LowStockResponse[ProductSummary])
async def low_stock_products(
    service: Annotated[ProductService, Depends(get_product_service)],
    threshold: Annotated[int, Query(ge=0, le=100)] = 5,
) -> LowStockResponse[ProductSummary]:
    return await service.find_low_stock_products(threshold=threshold)


@router.get("/products/{product_id}", response_model=Product)
async def get_product(
    product_id: Annotated[int, Path(gt=0)],
    service: Annotated[ProductService, Depends(get_product_service)],
) -> Product:
    return await service.get_product(product_id)
