from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator


class OrderLineItem(BaseModel):
    product_id: int
    name: str
    quantity: int
    total: str

    model_config = ConfigDict(extra="ignore")


class OrderSummary(BaseModel):
    id: int
    status: str
    currency: str
    total: str
    date_created: str | None = None
    line_items_count: int = Field(alias="line_items_count", default=0)

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Order(BaseModel):
    id: int
    status: str
    currency: str
    total: str
    date_created: str | None = None
    date_modified: str | None = None
    payment_method: str | None = None
    payment_method_title: str | None = None
    customer_id: int
    line_items: list[OrderLineItem] = Field(default_factory=list)

    model_config = ConfigDict(extra="ignore")

    @field_validator("line_items", mode="before")
    @classmethod
    def _coerce_none_line_items(cls, value: Any) -> Any:
        if value is None:
            return []
        return value

    @computed_field  # type: ignore[prop-decorator]
    @property
    def line_items_count(self) -> int:
        return sum(item.quantity for item in self.line_items)
