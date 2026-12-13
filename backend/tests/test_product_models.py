import json

import pytest
from pydantic import ValidationError

from app.models.products import Product, ProductSummary


def test_product_normalization_drops_extra() -> None:
    raw_data = {
        "id": 200,
        "name": "Super Widget",
        "sku": "WIDGET-01",
        "price": "19.99",
        "regular_price": "29.99",
        "sale_price": "19.99",
        "manage_stock": True,
        "stock_status": "instock",
        "stock_quantity": 42,
        "status": "publish",
        "internal_notes": "Do not show to customer",
        "meta_data": [],
    }

    product = Product.model_validate(raw_data)

    # Assert allowed fields
    assert product.id == 200
    assert product.stock_quantity == 42

    # Assert extra dropped
    assert not hasattr(product, "internal_notes")
    assert not hasattr(product, "meta_data")


def test_product_missing_optional_fields() -> None:
    raw_data = {
        "id": 201,
        "name": "Basic Widget",
        "sku": "WIDGET-02",
        "price": "9.99",
        "regular_price": "9.99",
        "sale_price": "",
        "manage_stock": False,
        "stock_status": "instock",
        "status": "publish",
    }
    product = Product.model_validate(raw_data)
    assert product.stock_quantity is None


def test_product_invalid_missing_required() -> None:
    raw_data = {"name": "Bad Widget"}
    with pytest.raises(ValidationError):
        Product.model_validate(raw_data)


@pytest.mark.parametrize(
    ("raw_qty", "expected_type"),
    [
        (2, int),
        (2.0, float),
        (2.5, float),
        (None, type(None)),
    ],
)
def test_product_and_summary_support_int_float_and_none_stock_serialization(
    raw_qty: float | None,
    expected_type: type[int] | type[float] | type[None],
) -> None:
    summary = ProductSummary(
        id=300,
        name="Weighted Tea",
        sku="TEA-01",
        price="12.50",
        stock_status="instock",
        stock_quantity=raw_qty,
        status="publish",
    )
    product = Product(
        id=300,
        name="Weighted Tea",
        sku="TEA-01",
        price="12.50",
        regular_price="12.50",
        sale_price="",
        manage_stock=True,
        stock_status="instock",
        stock_quantity=raw_qty,
        status="publish",
    )
    assert isinstance(summary.stock_quantity, expected_type)
    assert isinstance(product.stock_quantity, expected_type)
    assert json.loads(summary.model_dump_json())["stock_quantity"] == raw_qty
    assert json.loads(product.model_dump_json())["stock_quantity"] == raw_qty
