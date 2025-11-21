import pytest
from httpx import AsyncClient
from backend.models import InventoryItem, Order

pytestmark = pytest.mark.anyio

async def create_test_order(client: AsyncClient, status="placed"):
    """Helper function to create an order for testing."""
    inventory_item = await InventoryItem.create(name="Test Product", quantity=10)
    order_payload = {
        "contact_name": "Test User",
        "contact_email": "test@example.com",
        "delivery_address": "123 Test St",
        "items": [
            {
                "product_public_id": inventory_item.public_id,
                "quantity": 1,
                "price_at_purchase": 9.99,
            }
        ],
    }
    response = await client.post("/api/v1/orders/", json=order_payload)
    assert response.status_code == 201
    order_data = response.json()

    if status != "placed":
        # Manually update status for testing different scenarios
        order = await Order.get(public_id=order_data["public_id"])
        order.status = status
        await order.save()
        order_data["status"] = status

    return order_data


async def test_ship_order_success(client: AsyncClient):
    """Test successfully shipping a 'placed' order."""
    order = await create_test_order(client, status="placed")
    order_public_id = order["public_id"]

    shipping_payload = {"tracking_number": "12345XYZ"}
    response = await client.post(f"/api/v1/management/orders/{order_public_id}/ship", json=shipping_payload)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "shipped"
    assert any(event["event_type"] == "order_shipped" for event in data["events"])
    shipped_event = next(event for event in data["events"] if event["event_type"] == "order_shipped")
    assert shipped_event["data"]["tracking_number"] == "12345XYZ"


async def test_ship_order_invalid_status(client: AsyncClient):
    """Test that an order cannot be shipped if not in 'placed' status."""
    order = await create_test_order(client, status="shipped")
    order_public_id = order["public_id"]

    shipping_payload = {"tracking_number": "999"}
    response = await client.post(f"/api/v1/management/orders/{order_public_id}/ship", json=shipping_payload)

    assert response.status_code == 400
    assert "cannot be shipped" in response.json()["detail"]


async def test_cancel_placed_order_success(client: AsyncClient):
    """Test successfully cancelling a 'placed' order."""
    order = await create_test_order(client, status="placed")
    order_public_id = order["public_id"]

    cancel_payload = {"reason": "Customer request"}
    response = await client.post(f"/api/v1/management/orders/{order_public_id}/cancel", json=cancel_payload)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "cancelled"
    assert any(event["event_type"] == "order_cancelled" for event in data["events"])
    cancelled_event = next(event for event in data["events"] if event["event_type"] == "order_cancelled")
    assert cancelled_event["data"]["reason"] == "Customer request"


async def test_cancel_shipped_order_success(client: AsyncClient):
    """Test successfully cancelling a 'shipped' order."""
    order = await create_test_order(client, status="placed")
    order_public_id = order["public_id"]

    # First, ship the order
    await client.post(f"/api/v1/management/orders/{order_public_id}/ship", json={"tracking_number": "SHIP123"})


    # Then, cancel it
    cancel_payload = {"reason": "Shipped in error"}
    response = await client.post(f"/api/v1/management/orders/{order_public_id}/cancel", json=cancel_payload)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "cancelled"


async def test_cancel_order_invalid_status(client: AsyncClient):
    """Test that an order cannot be cancelled if already cancelled."""
    order = await create_test_order(client, status="cancelled")
    order_public_id = order["public_id"]

    cancel_payload = {"reason": "Trying again"}
    response = await client.post(f"/api/v1/management/orders/{order_public_id}/cancel", json=cancel_payload)

    assert response.status_code == 400
    assert "cannot be cancelled" in response.json()["detail"]


async def test_ship_order_not_found(client: AsyncClient):
    """Test shipping a non-existent order."""
    response = await client.post("/api/v1/management/orders/nonexistent/ship", json={"tracking_number": "123"})
    assert response.status_code == 404


async def test_cancel_order_not_found(client: AsyncClient):
    """Test cancelling a non-existent order."""
    response = await client.post("/api/v1/management/orders/nonexistent/cancel", json={"reason": "not found"})
    assert response.status_code == 404