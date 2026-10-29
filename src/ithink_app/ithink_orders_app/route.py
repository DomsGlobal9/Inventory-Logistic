from typing import Annotated
from fastapi import APIRouter, Query, status
from src.ithink_app.ithink_errors import awbs_from_query
from src.ithink_app.ithink_orders_app.controller import ithink_orders_controller
from src.ithink_app.ithink_orders_app.schemas import (
    AwbListRequest,
    AwbListResponse,
    AwbWindowQuery,
    CancelOrdersResponse,
    CreateOrderRequest,
    CreateOrderResponse,
    OrderCountQuery,
    OrderCountResponse,
    OrderListResponse,
    OrderQuery,
    SyncOrderRequest,
    SyncOrderResponse,
    TrackingResponse,
    UpdatePaymentRequest,
)
from src.ithink_app.ithink_schemas import MessageResponse

router = APIRouter(prefix="/orders", tags=["iThink Orders"])

MAX_TRACK = 10


@router.post(
    "",
    response_model=CreateOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order and book a courier (charged)",
    description="⚠️ iThink assigns a courier and an AWB straight away and charges the freight to the iThink wallet. "
    "Use `/ithink/orders/sync` to only push the order without booking.",
)
async def create_order(request: CreateOrderRequest):
    return await ithink_orders_controller.create_order(request)


@router.post(
    "/sync",
    response_model=SyncOrderResponse,
    summary="Push an order to iThink without booking a courier",
    description="The order appears in the iThink panel to be processed later; no AWB and no charge.",
)
async def sync_order(request: SyncOrderRequest):
    return await ithink_orders_controller.sync_order(request)


@router.get("", response_model=OrderListResponse, summary="Orders (shipments) by date range, AWB or order number")
async def list_orders(query: Annotated[OrderQuery, Query()]):
    return await ithink_orders_controller.list_orders(query)


@router.get("/count", response_model=OrderCountResponse, summary="Number of orders in a date range (max 3 months)")
async def count_orders(query: Annotated[OrderCountQuery, Query()]):
    return await ithink_orders_controller.count_orders(query)


@router.get("/awbs", response_model=AwbListResponse, summary="AWB numbers created in a time window (max 30 minutes)")
async def list_awbs(query: Annotated[AwbWindowQuery, Query()]):
    return await ithink_orders_controller.list_awbs(query)


@router.get("/track", response_model=TrackingResponse, summary="Track shipments (max 10 AWBs)")
async def track(awb_numbers: Annotated[str, Query(min_length=6, description="Comma-separated AWB numbers")]):
    return await ithink_orders_controller.track(awbs_from_query(awb_numbers, MAX_TRACK))


@router.post(
    "/cancel",
    response_model=CancelOrdersResponse,
    summary="Cancel orders by AWB (max 100)",
    description="Works before the courier picks the parcel up.",
)
async def cancel_orders(request: AwbListRequest):
    return await ithink_orders_controller.cancel_orders(request.awb_numbers)


@router.post("/update-payment", response_model=MessageResponse, summary="Update an order's payment (COD → prepaid)")
async def update_payment(request: UpdatePaymentRequest):
    return await ithink_orders_controller.update_payment(request.awb_number)
