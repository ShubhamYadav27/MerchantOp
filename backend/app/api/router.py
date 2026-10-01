from typing import Annotated

from fastapi import APIRouter, Depends

from app.clients.woocommerce import WooCommerceClient
from app.models.orders import Order, OrderSummary
from app.models.pagination import PaginatedResponse
from app.models.products import Product, ProductSummary
from app.services.orders import OrderService
from app.services.products import ProductService

router = APIRouter(prefix="/api")


def get_wc_client() -> WooCommerceClient:
    return WooCommerceClient()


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
    page: int = 1,
    per_page: int = 10,
    status: str | None = None,
    search: str | None = None,
) -> PaginatedResponse[OrderSummary]:
    return await service.list_orders(
        page=page, per_page=per_page, status=status, search=search
    )


@router.get("/orders/{order_id}", response_model=Order)
async def get_order(
    order_id: int,
    service: Annotated[OrderService, Depends(get_order_service)],
) -> Order:
    return await service.get_order(order_id)


@router.get("/products", response_model=PaginatedResponse[ProductSummary])
async def search_products(
    service: Annotated[ProductService, Depends(get_product_service)],
    query: str | None = None,
    page: int = 1,
    per_page: int = 10,
) -> PaginatedResponse[ProductSummary]:
    return await service.list_products(search=query, page=page, per_page=per_page)


@router.get("/products/low-stock", response_model=PaginatedResponse[ProductSummary])
async def low_stock_products(
    service: Annotated[ProductService, Depends(get_product_service)],
    threshold: int = 5,
) -> PaginatedResponse[ProductSummary]:
    return await service.find_low_stock_products(threshold=threshold)


@router.get("/products/{product_id}", response_model=Product)
async def get_product(
    product_id: int,
    service: Annotated[ProductService, Depends(get_product_service)],
) -> Product:
    return await service.get_product(product_id)
