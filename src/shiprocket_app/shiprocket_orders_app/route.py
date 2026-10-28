from typing import Annotated
from fastapi import APIRouter, Path, Query, status
from src.shiprocket_app.shiprocket_orders_app.controller import shiprocket_orders_controller
from src.shiprocket_app.shiprocket_orders_app.schemas import (
    ActionResponse,
    BulkActionResponse,
    BulkUpdateDeliveryAddressRequest,
    CancelOrdersRequest,
    ChangePickupLocationRequest,
    CreateOrderResponse,
    OrderDetail,
    OrderListQuery,
    OrderListResponse,
    OrderRequest,
    UpdateDeliveryAddressRequest,
    UpdateOrderResponse,
)

router = APIRouter(
    prefix="/orders",
    tags=["Shiprocket Orders"],
)

OrderId = Annotated[int, Path(..., ge=1, description="Shiprocket order ID")]


@router.get("", response_model=OrderListResponse, summary="List orders")
async def list_orders(query: Annotated[OrderListQuery, Query()]):
    return await shiprocket_orders_controller.list_orders(query)


@router.post(
    "",
    response_model=CreateOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a custom order",
    description="Creates the order in Shiprocket (status NEW). No courier is assigned and nothing is charged.",
)
async def create_order(request: OrderRequest):
    return await shiprocket_orders_controller.create_order(request)


@router.put(
    "",
    response_model=UpdateOrderResponse,
    summary="Update an order",
    description="Same body as create, matched by `channel_order_id`. Shiprocket only updates items, payment and dimensions, and only before a courier (AWB) is assigned.",
)
async def update_order(request: OrderRequest):
    return await shiprocket_orders_controller.update_order(request)


@router.post("/cancel", response_model=ActionResponse, summary="Cancel orders")
async def cancel_orders(request: CancelOrdersRequest):
    return await shiprocket_orders_controller.cancel_orders(request)


@router.patch("/pickup-location", response_model=ActionResponse, summary="Change the pickup location of orders")
async def change_pickup_location(request: ChangePickupLocationRequest):
    return await shiprocket_orders_controller.change_pickup_location(request)


@router.patch(
    "/delivery-address",
    response_model=BulkActionResponse,
    summary="Update the delivery address of several orders",
    description=(
        "Applies one address to every order in `order_ids` (Shiprocket updates one order per call, so each is sent separately). "
        "Returns 200 with per-order `updated` / `failed` lists; if no order could be updated, returns the first error's status."
    ),
)
async def update_delivery_address_bulk(request: BulkUpdateDeliveryAddressRequest):
    return await shiprocket_orders_controller.update_delivery_address_bulk(request)


@router.post(
    "/export",
    response_model=ActionResponse,
    summary="Export orders as CSV",
    description="Shiprocket emails a CSV download link to the API user's email address.",
)
async def export_orders():
    return await shiprocket_orders_controller.export_orders()


@router.get("/{order_id}", response_model=OrderDetail, summary="Get order details")
async def get_order(order_id: OrderId):
    return await shiprocket_orders_controller.get_order(order_id)


@router.patch("/{order_id}/delivery-address", response_model=ActionResponse, summary="Update the customer's delivery address")
async def update_delivery_address(order_id: OrderId, request: UpdateDeliveryAddressRequest):
    return await shiprocket_orders_controller.update_delivery_address(order_id, request)
