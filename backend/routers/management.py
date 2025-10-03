import logging
from fastapi import APIRouter, HTTPException, Depends
from tortoise.transactions import in_transaction
from tortoise.exceptions import DoesNotExist
from typing import Optional
import datetime

from backend.models import Order, OrderEvent, generate_ksuid
from backend.schemas import (
    OrderStatusUpdateSchema, 
    OrderCancellationSchema, 
    OrderManagementResponseSchema,
    OrderPublicSchema,
    OrderItemPublicSchema,
    OrderEventPublicSchema
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/management",
    tags=["Management"],
)

async def to_full_order(order: Order) -> OrderPublicSchema:
    """Convert an Order model instance to OrderPublicSchema"""
    return OrderPublicSchema(
        contact_name=order.contact_name,
        contact_email=order.contact_email,
        delivery_address=order.delivery_address,
        public_id=order.public_id,
        order_id=order.order_id,
        status=order.status,
        items=[
            OrderItemPublicSchema(
                product_public_id=f"{(await i.item.first()).public_id}", 
                quantity=i.quantity, 
                public_id=i.public_id, 
                price_at_purchase=i.price_at_purchase
            ) for i in order.items
        ],
        events=[
            OrderEventPublicSchema(
                public_id=e.public_id, 
                event_type=e.event_type, 
                data=e.data, 
                occurred_at=e.occurred_at
            ) for e in order.events
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )

@router.patch("/orders/{order_public_id}/status", response_model=OrderManagementResponseSchema)
async def update_order_status(
    order_public_id: str,
    status_update: OrderStatusUpdateSchema
):
    """
    Update the status of an order (e.g., mark as shipped, delivered, etc.)
    This endpoint is typically used when an order progresses through fulfillment.
    """
    async with in_transaction() as conn:
        try:
            # Get the order with related data
            order = await Order.get(public_id=order_public_id, using_db=conn).prefetch_related(
                "items", "events"
            )
        except DoesNotExist:
            raise HTTPException(
                status_code=404, 
                detail=f"Order with public_id {order_public_id} not found."
            )
        
        # Check if the order can be updated (e.g., not already cancelled)
        if order.status == "cancelled":
            raise HTTPException(
                status_code=400,
                detail="Cannot update status of a cancelled order."
            )
        
        # Update the order status
        previous_status = order.status
        order.status = status_update.status
        order.updated_at = datetime.datetime.now()
        await order.save(using_db=conn, update_fields=['status', 'updated_at'])
        
        # Create an event for this status change
        event_data = {
            "previous_status": previous_status,
            "new_status": status_update.status,
            "message": f"Order status changed from {previous_status} to {status_update.status}"
        }
        
        # Add shipping-specific data if provided
        if status_update.tracking_number:
            event_data["tracking_number"] = status_update.tracking_number
        if status_update.carrier:
            event_data["carrier"] = status_update.carrier
        if status_update.notes:
            event_data["notes"] = status_update.notes
        
        # Determine event type based on new status
        event_type_map = {
            "processing": "order_processing",
            "packed": "order_packed",
            "shipped": "order_shipped",
            "out_for_delivery": "order_out_for_delivery",
            "delivered": "order_delivered",
            "returned": "order_returned"
        }
        
        event_type = event_type_map.get(status_update.status, f"status_changed_to_{status_update.status}")
        
        await OrderEvent.create(
            public_id=generate_ksuid(),
            order=order,
            event_type=event_type,
            data=event_data,
            using_db=conn
        )
        
        # Refresh order to get updated events
        order = await Order.get(id=order.id, using_db=conn).prefetch_related("items", "events")
        
        logger.info(f"Order {order.order_id} status updated from {previous_status} to {status_update.status}")
        
        return OrderManagementResponseSchema(
            success=True,
            message=f"Order status successfully updated to {status_update.status}",
            order=await to_full_order(order)
        )


@router.post("/orders/{order_public_id}/cancel", response_model=OrderManagementResponseSchema)
async def cancel_order(
    order_public_id: str,
    cancellation_data: OrderCancellationSchema
):
    """
    Cancel an order with a reason.
    This endpoint allows cancellation of orders that haven't been delivered yet.
    """
    async with in_transaction() as conn:
        try:
            # Get the order with related data
            order = await Order.get(public_id=order_public_id, using_db=conn).prefetch_related(
                "items", "events"
            )
        except DoesNotExist:
            raise HTTPException(
                status_code=404, 
                detail=f"Order with public_id {order_public_id} not found."
            )
        
        # Check if the order can be cancelled
        non_cancellable_statuses = ["cancelled", "delivered", "returned"]
        if order.status in non_cancellable_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot cancel order with status '{order.status}'."
            )
        
        # Update the order status to cancelled
        previous_status = order.status
        order.status = "cancelled"
        order.updated_at = datetime.datetime.now()
        await order.save(using_db=conn, update_fields=['status', 'updated_at'])
        
        # Create a cancellation event
        event_data = {
            "previous_status": previous_status,
            "reason": cancellation_data.reason,
            "message": f"Order cancelled: {cancellation_data.reason}"
        }
        
        if cancellation_data.refund_amount is not None:
            event_data["refund_amount"] = cancellation_data.refund_amount
        if cancellation_data.cancelled_by:
            event_data["cancelled_by"] = cancellation_data.cancelled_by
        
        await OrderEvent.create(
            public_id=generate_ksuid(),
            order=order,
            event_type="order_cancelled",
            data=event_data,
            using_db=conn
        )
        
        # TODO: In a real system, you would also:
        # 1. Restore inventory quantities if they were decremented
        # 2. Process refunds if payment was already made
        # 3. Send cancellation notifications to customer
        
        # Refresh order to get updated events
        order = await Order.get(id=order.id, using_db=conn).prefetch_related("items", "events")
        
        logger.info(f"Order {order.order_id} cancelled with reason: {cancellation_data.reason}")
        
        return OrderManagementResponseSchema(
            success=True,
            message=f"Order successfully cancelled",
            order=await to_full_order(order)
        )


@router.get("/orders/{order_public_id}", response_model=OrderPublicSchema)
async def get_order_details(order_public_id: str):
    """
    Get detailed information about an order.
    This is similar to the public endpoint but intended for management use.
    """
    try:
        order = await Order.get(public_id=order_public_id).prefetch_related(
            "items", "events"
        )
        return await to_full_order(order)
    except DoesNotExist:
        raise HTTPException(
            status_code=404, 
            detail=f"Order with public_id {order_public_id} not found."
        )