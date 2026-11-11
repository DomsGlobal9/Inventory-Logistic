from fastapi import APIRouter
from src.shiprocket_app.shiprocket_courier_app.controller import shiprocket_courier_controller
from src.shiprocket_app.shiprocket_courier_app.schemas import (
    AssignAwbRequest, AssignAwbResponse, LabelResponse, PickupResponse, ShipmentRef,
)

router = APIRouter(prefix="/courier", tags=["Shiprocket Courier"])


@router.post(
    "/assign-awb",
    response_model=AssignAwbResponse,
    summary="Book a courier for a shipment (charged)",
    description="⚠️ Assigns the AWB and charges the freight to the Shiprocket wallet. "
    "`assigned: false` with a message when Shiprocket refuses (e.g. low wallet balance).",
)
async def assign_awb(request: AssignAwbRequest):
    return await shiprocket_courier_controller.assign_awb(request)


@router.post(
    "/pickup",
    response_model=PickupResponse,
    summary="Ask the courier to collect a booked shipment (free)",
    description="POST /logistics/shipments already asks once; use this when its `pickup_requested` was false.",
)
async def generate_pickup(request: ShipmentRef):
    return await shiprocket_courier_controller.generate_pickup(request)


@router.post(
    "/label",
    response_model=LabelResponse,
    summary="Label PDF of a booked shipment (free)",
)
async def generate_label(request: ShipmentRef):
    return await shiprocket_courier_controller.generate_label(request)
