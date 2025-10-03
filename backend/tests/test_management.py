import pytest
from httpx import AsyncClient
from backend.models import Order, OrderItem, OrderEvent, InventoryItem
from backend.schemas import OrderManagementResponseSchema
import datetime

# Use anyio_backend fixture from conftest if not already picked up
pytestmark = pytest.mark.anyio


async def setup_test_inventory_item(name="Test Product", quantity=100, db_conn=None):
    """Helper to create a sample inventory item for tests"""
    item = await InventoryItem.create(name=name, quantity=quantity)
    return item


async def create_test_order(client: AsyncClient, inventory_item=None):
    """Helper to create a test order"""
    if not inventory_item:
        inventory_item = await setup_test_inventory_item()
    
    order_payload = {
        "contact_name": "Test User",
        "contact_email": "test@example.com",
        "delivery_address": "123 Test St, Testville",
        "items": [
            {
                "product_public_id": inventory_item.public_id,
                "quantity": 2,
                "price_at_purchase": 10.50
            }
        ]
    }
    response = await client.post("/api/v1/orders/", json=order_payload)
    assert response.status_code == 201
    return response.json()


# --- Update Order Status Tests ---

async def test_update_order_status_to_shipped(client: AsyncClient):
    """Test updating order status to shipped with tracking information"""
    # Create a test order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Update status to shipped
    update_payload = {
        "status": "shipped",
        "tracking_number": "TRACK123456",
        "carrier": "FedEx",
        "notes": "Shipped from warehouse A"
    }
    
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json=update_payload
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["success"] is True
    assert "successfully updated" in data["message"]
    assert data["order"]["status"] == "shipped"
    
    # Check that the event was created
    events = data["order"]["events"]
    shipped_event = next((e for e in events if e["event_type"] == "order_shipped"), None)
    assert shipped_event is not None
    assert shipped_event["data"]["tracking_number"] == "TRACK123456"
    assert shipped_event["data"]["carrier"] == "FedEx"
    assert shipped_event["data"]["previous_status"] == "placed"


async def test_update_order_status_to_delivered(client: AsyncClient):
    """Test updating order status to delivered"""
    # Create a test order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # First update to shipped
    await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "shipped"}
    )
    
    # Then update to delivered
    update_payload = {
        "status": "delivered",
        "notes": "Left at front door"
    }
    
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json=update_payload
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["success"] is True
    assert data["order"]["status"] == "delivered"
    
    # Check that the event was created
    events = data["order"]["events"]
    delivered_event = next((e for e in events if e["event_type"] == "order_delivered"), None)
    assert delivered_event is not None
    assert delivered_event["data"]["previous_status"] == "shipped"


async def test_update_cancelled_order_status_fails(client: AsyncClient):
    """Test that updating a cancelled order's status fails"""
    # Create and cancel an order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Cancel the order
    await client.post(
        f"/api/v1/management/orders/{order_public_id}/cancel",
        json={"reason": "Customer requested cancellation"}
    )
    
    # Try to update status
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "shipped"}
    )
    
    assert response.status_code == 400
    assert "Cannot update status of a cancelled order" in response.json()["detail"]


async def test_update_nonexistent_order_status(client: AsyncClient):
    """Test updating status of non-existent order returns 404"""
    non_existent_id = "000000000000000000000000000"
    
    response = await client.patch(
        f"/api/v1/management/orders/{non_existent_id}/status",
        json={"status": "shipped"}
    )
    
    assert response.status_code == 404


# --- Cancel Order Tests ---

async def test_cancel_order_success(client: AsyncClient):
    """Test successfully cancelling an order"""
    # Create a test order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Cancel the order
    cancel_payload = {
        "reason": "Customer changed mind",
        "refund_amount": 21.00,
        "cancelled_by": "customer"
    }
    
    response = await client.post(
        f"/api/v1/management/orders/{order_public_id}/cancel",
        json=cancel_payload
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["success"] is True
    assert "successfully cancelled" in data["message"]
    assert data["order"]["status"] == "cancelled"
    
    # Check that the cancellation event was created
    events = data["order"]["events"]
    cancel_event = next((e for e in events if e["event_type"] == "order_cancelled"), None)
    assert cancel_event is not None
    assert cancel_event["data"]["reason"] == "Customer changed mind"
    assert cancel_event["data"]["refund_amount"] == 21.00
    assert cancel_event["data"]["cancelled_by"] == "customer"


async def test_cancel_already_cancelled_order_fails(client: AsyncClient):
    """Test that cancelling an already cancelled order fails"""
    # Create and cancel an order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Cancel the order first time
    await client.post(
        f"/api/v1/management/orders/{order_public_id}/cancel",
        json={"reason": "First cancellation"}
    )
    
    # Try to cancel again
    response = await client.post(
        f"/api/v1/management/orders/{order_public_id}/cancel",
        json={"reason": "Second cancellation attempt"}
    )
    
    assert response.status_code == 400
    assert "Cannot cancel order with status 'cancelled'" in response.json()["detail"]


async def test_cancel_delivered_order_fails(client: AsyncClient):
    """Test that cancelling a delivered order fails"""
    # Create an order and mark it as delivered
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Update to delivered status
    await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "delivered"}
    )
    
    # Try to cancel
    response = await client.post(
        f"/api/v1/management/orders/{order_public_id}/cancel",
        json={"reason": "Trying to cancel delivered order"}
    )
    
    assert response.status_code == 400
    assert "Cannot cancel order with status 'delivered'" in response.json()["detail"]


async def test_cancel_nonexistent_order(client: AsyncClient):
    """Test cancelling non-existent order returns 404"""
    non_existent_id = "000000000000000000000000000"
    
    response = await client.post(
        f"/api/v1/management/orders/{non_existent_id}/cancel",
        json={"reason": "Cancelling non-existent order"}
    )
    
    assert response.status_code == 404


# --- Get Order Details Tests ---

async def test_get_order_details_management(client: AsyncClient):
    """Test getting order details through management endpoint"""
    # Create a test order
    order_data = await create_test_order(client)
    order_public_id = order_data["public_id"]
    
    # Get order details
    response = await client.get(f"/api/v1/management/orders/{order_public_id}")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["public_id"] == order_public_id
    assert data["contact_name"] == "Test User"
    assert data["status"] == "placed"
    assert len(data["items"]) == 1
    assert len(data["events"]) >= 1  # Should have at least 'order_placed' event


async def test_get_nonexistent_order_management(client: AsyncClient):
    """Test getting non-existent order returns 404"""
    non_existent_id = "000000000000000000000000000"
    
    response = await client.get(f"/api/v1/management/orders/{non_existent_id}")
    
    assert response.status_code == 404


# --- Integration Tests ---

async def test_order_lifecycle_flow(client: AsyncClient):
    """Test complete order lifecycle: create -> process -> ship -> deliver"""
    # Create order
    inventory_item = await setup_test_inventory_item("Lifecycle Product", 50)
    order_data = await create_test_order(client, inventory_item)
    order_public_id = order_data["public_id"]
    
    # Update to processing
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "processing", "notes": "Payment confirmed"}
    )
    assert response.status_code == 200
    assert response.json()["order"]["status"] == "processing"
    
    # Update to packed
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "packed", "notes": "Ready for shipping"}
    )
    assert response.status_code == 200
    assert response.json()["order"]["status"] == "packed"
    
    # Update to shipped
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={
            "status": "shipped",
            "tracking_number": "LIFE123",
            "carrier": "UPS"
        }
    )
    assert response.status_code == 200
    assert response.json()["order"]["status"] == "shipped"
    
    # Update to delivered
    response = await client.patch(
        f"/api/v1/management/orders/{order_public_id}/status",
        json={"status": "delivered", "notes": "Signed by recipient"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["order"]["status"] == "delivered"
    
    # Verify all events are recorded
    events = data["order"]["events"]
    event_types = [e["event_type"] for e in events]
    assert "order_placed" in event_types
    assert "order_processing" in event_types
    assert "order_packed" in event_types
    assert "order_shipped" in event_types
    assert "order_delivered" in event_types


async def test_cancel_order_at_different_stages(client: AsyncClient):
    """Test cancelling orders at different stages of processing"""
    # Test 1: Cancel order in 'placed' status
    order1 = await create_test_order(client)
    response = await client.post(
        f"/api/v1/management/orders/{order1['public_id']}/cancel",
        json={"reason": "Cancelled while placed"}
    )
    assert response.status_code == 200
    
    # Test 2: Cancel order in 'processing' status
    order2 = await create_test_order(client)
    await client.patch(
        f"/api/v1/management/orders/{order2['public_id']}/status",
        json={"status": "processing"}
    )
    response = await client.post(
        f"/api/v1/management/orders/{order2['public_id']}/cancel",
        json={"reason": "Cancelled while processing"}
    )
    assert response.status_code == 200
    
    # Test 3: Cancel order in 'shipped' status (should succeed)
    order3 = await create_test_order(client)
    await client.patch(
        f"/api/v1/management/orders/{order3['public_id']}/status",
        json={"status": "shipped", "tracking_number": "SHIP123"}
    )
    response = await client.post(
        f"/api/v1/management/orders/{order3['public_id']}/cancel",
        json={"reason": "Cancelled after shipping", "notes": "Return initiated"}
    )
    assert response.status_code == 200  # Cancelling shipped order is allowed