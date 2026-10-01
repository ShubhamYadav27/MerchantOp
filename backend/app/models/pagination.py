from pydantic import BaseModel


class PaginatedResponse[T](BaseModel):
    items: list[T]
    page: int
    per_page: int
    total_items: int | None = None
    total_pages: int | None = None
