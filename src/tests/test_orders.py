import pytest
from fastapi.testclient import TestClient

from app.features.auth.models import User
from app.features.orders.models import Order, OrderEvent, OrderItem
from app.features.auth.security import get_password_hash


async def _create_order_for_user(user: User, status: str, contact_suffix: str = "") -> Order:
    order_id = await Order.generate_next_order_id()
    return await Order.create(
        order_id=order_id,
        contact_name=f"Test User {contact_suffix}".strip(),
        contact_email=f"test{contact_suffix}@example.com",
        delivery_address="123 Test Street",
        status=status,
        user=user,
    )


async def _create_user(username: str, email: str, role: str, password: str) -> User:
    return await User.create(
        username=username,
        email=email,
        role=role,
        hashed_password=get_password_hash(password),
    )


async def _reset_orders_data() -> None:
    await OrderItem.all().delete()
    await OrderEvent.all().delete()
    await Order.all().delete()


@pytest.mark.asyncio
async def test_list_orders_filters_by_multiple_statuses(
    app_for_testing,
):
    admin_password = "admin-pass-123"

    with TestClient(app_for_testing) as client:
        await _reset_orders_data()
        admin_user = await _create_user(
            "filter-admin",
            "filter-admin@example.com",
            "admin",
            admin_password,
        )
        customer_one = await _create_user(
            "filter-customer-one",
            "filter-customer-one@example.com",
            "customer",
            "password-1",
        )
        customer_two = await _create_user(
            "filter-customer-two",
            "filter-customer-two@example.com",
            "customer",
            "password-2",
        )

        await _create_order_for_user(customer_one, "placed", "one-placed")
        await _create_order_for_user(customer_two, "shipped", "two-shipped")
        await _create_order_for_user(admin_user, "cancelled", "admin-cancelled")

        token_response = client.post(
            "/api/v1/auth/token",
            data={"username": admin_user.username, "password": admin_password},
        )
        assert token_response.status_code == 200
        client.headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.get(
            "/api/v1/orders/",
            params=[("status", "placed"), ("status", "shipped")],
        )
        response_status = response.status_code
        response_data = response.json()

        await _reset_orders_data()
        await User.filter(
            username__in=[
                admin_user.username,
                customer_one.username,
                customer_two.username,
            ]
        ).delete()

    assert response_status == 200

    data = response_data
    assert len(data) == 2
    assert {order["status"] for order in data} == {"placed", "shipped"}


@pytest.mark.asyncio
async def test_list_orders_filters_for_customer_scope(
    app_for_testing,
):
    customer_password = "customer-pass-123"

    with TestClient(app_for_testing) as client:
        await _reset_orders_data()
        customer_user = await _create_user(
            "filter-customer",
            "filter-customer@example.com",
            "customer",
            customer_password,
        )
        other_customer = await _create_user(
            "filter-other-customer",
            "filter-other-customer@example.com",
            "customer",
            "password-3",
        )

        await _create_order_for_user(customer_user, "placed", "customer-placed")
        await _create_order_for_user(customer_user, "shipped", "customer-shipped")
        await _create_order_for_user(other_customer, "placed", "other-placed")

        token_response = client.post(
            "/api/v1/auth/token",
            data={"username": customer_user.username, "password": customer_password},
        )
        assert token_response.status_code == 200
        client.headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.get(
            "/api/v1/orders/",
            params=[("status", "placed"), ("status", "shipped")],
        )
        response_status = response.status_code
        response_data = response.json()

        await _reset_orders_data()
        await User.filter(
            username__in=[
                customer_user.username,
                other_customer.username,
            ]
        ).delete()

    assert response_status == 200

    data = response_data
    assert len(data) == 2
    assert {order["status"] for order in data} == {"placed", "shipped"}
    assert {order["contact_email"] for order in data} == {
        "testcustomer-placed@example.com",
        "testcustomer-shipped@example.com",
    }
