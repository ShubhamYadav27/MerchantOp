import pytest
from pydantic import ValidationError

from app.models.products import Product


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
