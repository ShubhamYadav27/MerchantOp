from pydantic import BaseModel


class PaginatedResponse[T](BaseModel):
    items: list[T]
    page: int
    per_page: int
    total_items: int | None = None
    total_pages: int | None = None


class LowStockResponse[T](PaginatedResponse[T]):
    scanned_items: int = 0
    scanned_pages: int = 0
    truncated: bool = False
