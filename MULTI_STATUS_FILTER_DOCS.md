# Multi-Status Filter Feature for list_orders Endpoint

## Overview

The `list_orders` endpoint has been enhanced to support filtering by multiple order statuses in a single API request. This allows clients to retrieve orders with specific statuses without making multiple API calls.

## Implementation Details

### Endpoint
```
GET /api/v1/orders/
```

### New Query Parameter
- **`status`** (optional): List of status values to filter by
  - Type: `List[str]`
  - Can be specified multiple times in the query string
  - When not provided, all orders are returned (subject to user permissions)

### Example Usage

#### Single Status Filter
```bash
GET /api/v1/orders/?status=placed
```
Returns only orders with status "placed"

#### Multiple Status Filter
```bash
GET /api/v1/orders/?status=shipped&status=cancelled
```
Returns orders with status "shipped" OR "cancelled"

#### Combined with Pagination
```bash
GET /api/v1/orders/?status=placed&status=shipped&page=2&size=10
```
Returns the second page of orders (10 per page) that have status "placed" OR "shipped"

### Available Status Values

Based on the codebase analysis, the following status values are used:
- `pending_payment` - Default status when an order is created
- `placed` - Order has been placed and payment confirmed
- `shipped` - Order has been shipped to the customer
- `cancelled` - Order has been cancelled
- `delivered` - Order has been delivered (referenced in comments but not explicitly set in code)

### Implementation Code

The status filter is implemented in the `list_orders` function in `src/app/features/orders/router.py`:

```python
@router.get("/", response_model=List[OrderPublicSchema])
async def list_orders(
    current_user: Annotated[AuthUser, Depends(get_current_active_user)],
    page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100),
    status: Optional[List[str]] = Query(None, description="Filter by order status. Can provide multiple values.")
):
    offset = (page - 1) * size
    query = Order.all().prefetch_related("user", "items__item", "events").order_by("-created_at")
    if current_user.role != "admin":
        query = query.filter(user_id=current_user.id)
    
    # Apply status filter if provided
    if status:
        query = query.filter(status__in=status)
    
    orders = await query.offset(offset).limit(size)
    return [await _to_order_public_schema(order) for order in orders]
```

### Key Features

1. **Multiple Values**: Clients can specify multiple status values by repeating the `status` parameter
2. **OR Logic**: When multiple statuses are provided, orders matching ANY of the specified statuses are returned
3. **User Permissions**: Regular users only see their own orders, while admins see all orders
4. **Pagination Compatible**: The status filter works seamlessly with existing pagination parameters
5. **Optional Parameter**: When no status filter is provided, the endpoint behaves as before

### Testing

Comprehensive tests have been added to verify the functionality:
- Testing with no filter (returns all orders)
- Testing with single status filter
- Testing with multiple status filters
- Testing empty results when filtering for non-existent statuses
- Testing pagination with status filters
- Testing admin vs regular user permissions with filters

### API Response

The response format remains unchanged - it returns a list of `OrderPublicSchema` objects filtered by the specified statuses.

### Performance Considerations

The filter is applied at the database query level using Tortoise ORM's `filter(status__in=status)` method, which translates to an efficient SQL `IN` clause. This ensures good performance even with large datasets.