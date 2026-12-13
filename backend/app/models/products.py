from pydantic import BaseModel, ConfigDict


class ProductSummary(BaseModel):
    id: int
    name: str
    sku: str
    price: str
    stock_status: str
    stock_quantity: int | float | None = None
    status: str

    model_config = ConfigDict(extra="ignore")


class Product(BaseModel):
    id: int
    name: str
    sku: str
    price: str
    regular_price: str
    sale_price: str
    manage_stock: bool
    stock_status: str
    stock_quantity: int | float | None = None
    status: str
    date_created: str | None = None
    date_modified: str | None = None

    model_config = ConfigDict(extra="ignore")
