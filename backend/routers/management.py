import logging
from fastapi import APIRouter, HTTPException
from tortoise.transactions import in_transaction
from tortoise.exceptions import DoesNotExist
import datetime

from backend.models import Order, OrderEvent, generate_ksuid
from backend.schemas import (
    OrderPublicSchema,
    OrderUpdateShippingInfoSchema,
    OrderCancelSchema,
)
from .order_utils import to_full_order

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/management/orders",
    tags=["Management"],
)

@router.post("/{order_public_id}/ship", response_model=OrderPublicSchema)
async def ship_order(order_public_id: str, shipping_info: OrderUpdateShippingInfoSchema):
    async with in_transaction() as conn:
        try:
            order = await Order.get(public_id=order_public_id, using_db=conn)
        except DoesNotExist:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.status != "placed":
            raise HTTPException(status_code=400, detail=f"Order in status '{order.status}' cannot be shipped.")

        order.status = "shipped"
        order.updated_at = datetime.datetime.now(datetime.timezone.utc)
        await order.save(using_db=conn, update_fields=['status', 'updated_at'])

        await OrderEvent.create(
            public_id=generate_ksuid(),
            order=order,
            event_type="order_shipped",
            data={"tracking_number": shipping_info.tracking_number},
            using_db=conn
        )
        
        full_order = await Order.get(id=order.id, using_db=conn).prefetch_related("items", "events")
        return await to_full_order(full_order)

@router.post("/{order_public_id}/cancel", response_model=OrderPublicSchema)
async def cancel_order(order_public_id: str, cancel_info: OrderCancelSchema):
    async with in_transaction() as conn:
        try:
            order = await Order.get(public_id=order_public_id, using_db=conn)
        except DoesNotExist:
            raise HTTPException(status_code=404, detail="Order not found.")

        if order.status not in ["placed", "shipped"]:
            raise HTTPException(status_code=400, detail=f"Order in status '{order.status}' cannot be cancelled.")

        order.status = "cancelled"
        order.updated_at = datetime.datetime.now(datetime.timezone.utc)
        await order.save(using_db=conn, update_fields=['status', 'updated_at'])

        await OrderEvent.create(
            public_id=generate_ksuid(),
            order=order,
            event_type="order_cancelled",
            data={"reason": cancel_info.reason},
            using_db=conn
        )

        full_order = await Order.get(id=order.id, using_db=conn).prefetch_related("items", "events")
        return await to_full_order(full_order)