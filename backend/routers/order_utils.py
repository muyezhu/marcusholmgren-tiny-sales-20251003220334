"""Utility helpers shared across order related routers."""

from __future__ import annotations

from typing import Iterable

from backend.models import Order, OrderItem
from backend.schemas import (
    OrderEventPublicSchema,
    OrderItemPublicSchema,
    OrderPublicSchema,
)


async def to_full_order(order: Order) -> OrderPublicSchema:
    """Return a complete ``OrderPublicSchema`` representation for ``order``."""

    await order.fetch_related("items__item", "events")
    items: Iterable[OrderItem] = order.items  # type: ignore[assignment]

    order_items = [
        OrderItemPublicSchema(
            public_id=item.public_id,
            product_public_id=item.item.public_id,
            quantity=item.quantity,
            price_at_purchase=item.price_at_purchase,
        )
        for item in items
    ]

    sorted_events = sorted(order.events, key=lambda event: event.occurred_at)
    events = [
        OrderEventPublicSchema(
            public_id=event.public_id,
            event_type=event.event_type,
            data=event.data,
            occurred_at=event.occurred_at,
        )
        for event in sorted_events
    ]

    return OrderPublicSchema(
        contact_name=order.contact_name,
        contact_email=order.contact_email,
        delivery_address=order.delivery_address,
        public_id=order.public_id,
        order_id=order.order_id,
        status=order.status,
        items=order_items,
        events=events,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )

