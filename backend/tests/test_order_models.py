import pytest
from pydantic import ValidationError

from app.models.orders import Order


def test_order_normalization_drops_pii() -> None:
    raw_data = {
        "id": 100,
        "status": "processing",
        "currency": "USD",
        "total": "50.00",
        "customer_id": 42,
        "billing": {
            "first_name": "John",
            "last_name": "Doe",
            "email": "john@example.com",
            "phone": "555-1234",
            "address_1": "123 Main St",
        },
        "shipping": {
            "first_name": "John",
            "last_name": "Doe",
            "address_1": "123 Main St",
        },
        "line_items": [
            {
                "product_id": 1,
                "name": "Widget",
                "quantity": 2,
                "total": "50.00",
                "meta_data": [{"key": "internal", "value": "secret"}],
            }
        ],
    }

    order = Order.model_validate(raw_data)

    # Assert PII is not present
    assert not hasattr(order, "billing")
    assert not hasattr(order, "shipping")

    # Assert allowed fields
    assert order.id == 100
    assert order.customer_id == 42
    assert len(order.line_items) == 1
    assert order.line_items_count == 2
    # Must serialize as a computed field in JSON/dict output
    dumped = order.model_dump()
    assert dumped["line_items_count"] == 2
    assert '"line_items_count":2' in order.model_dump_json()

    # Assert line item PII/meta is dropped
    assert not hasattr(order.line_items[0], "meta_data")
    assert order.line_items[0].product_id == 1


def test_order_missing_optional_fields() -> None:
    raw_data = {
        "id": 101,
        "status": "completed",
        "currency": "EUR",
        "total": "10.00",
        "customer_id": 0,
    }
    order = Order.model_validate(raw_data)
    assert order.date_created is None
    assert len(order.line_items) == 0
    assert order.line_items_count == 0
    assert order.model_dump()["line_items_count"] == 0


def test_order_none_line_items_handled() -> None:
    raw_data = {
        "id": 102,
        "status": "pending",
        "currency": "USD",
        "total": "0.00",
        "customer_id": 0,
        "line_items": None,
    }
    order = Order.model_validate(raw_data)
    assert order.line_items == []
    assert order.line_items_count == 0


def test_order_summary_normalization() -> None:
    # Service creates this
    pass  # covered in test_order_service.py


def test_order_invalid_missing_required() -> None:
    raw_data = {"status": "completed"}
    with pytest.raises(ValidationError):
        Order.model_validate(raw_data)
