from __future__ import annotations

import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.models import Order, OrderEvent, generate_ksuid
from backend.routers.order_utils import to_full_order
from backend.schemas import (
    OrderCancelRequest,
    OrderPublicSchema,
    OrderShippingUpdateSchema,
)


router = APIRouter(
    prefix="/management/orders",
    tags=["Order Management"],
)


async def _get_order_or_404(order_public_id: str) -> Order:
    order = await Order.get_or_none(public_id=order_public_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


def _ensure_transition_allowed(
    order: Order,
    *,
    disallowed_statuses: Optional[set[str]] = None,
    allowed_statuses: Optional[set[str]] = None,
) -> None:
    if allowed_statuses and order.status not in allowed_statuses:
        raise HTTPException(
            status_code=409,
            detail=f"Order in status '{order.status}' cannot transition to the requested state.",
        )

    disallowed = disallowed_statuses or set()
    if order.status in disallowed:
        raise HTTPException(
            status_code=409,
            detail=f"Order is already {order.status} and cannot transition.",
        )


@router.post("/{order_public_id}/ship", response_model=OrderPublicSchema)
async def mark_order_as_shipped(
    order_public_id: str, update: OrderShippingUpdateSchema
) -> OrderPublicSchema:
    order = await _get_order_or_404(order_public_id)
    _ensure_transition_allowed(
        order,
        disallowed_statuses={"cancelled", "shipped"},
        allowed_statuses={"placed"},
    )

    shipped_at = update.shipped_at or datetime.datetime.now(datetime.timezone.utc)

    order.status = "shipped"
    await order.save(update_fields=["status"])

    event_payload = {
        "tracking_number": update.tracking_number,
        "carrier": update.carrier,
        "shipped_at": shipped_at.isoformat(),
    }

    await OrderEvent.create(
        public_id=generate_ksuid(),
        order=order,
        event_type="order_shipped",
        data=event_payload,
    )

    return await to_full_order(order)


@router.post("/{order_public_id}/cancel", response_model=OrderPublicSchema)
async def cancel_order(order_public_id: str, cancel_request: OrderCancelRequest) -> OrderPublicSchema:
    order = await _get_order_or_404(order_public_id)
    _ensure_transition_allowed(order, disallowed_statuses={"cancelled", "shipped"})

    order.status = "cancelled"
    await order.save(update_fields=["status"])

    event_payload = {"reason": cancel_request.reason} if cancel_request.reason else None

    await OrderEvent.create(
        public_id=generate_ksuid(),
        order=order,
        event_type="order_cancelled",
        data=event_payload,
    )

    return await to_full_order(order)

