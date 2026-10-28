from fastapi import APIRouter, status
from src.shiprocket_app.shiprocket_pickup_app.controller import shiprocket_pickup_controller
from src.shiprocket_app.shiprocket_pickup_app.schemas import (
    AddPickupLocationRequest,
    AddPickupLocationResponse,
    PickupLocationListResponse,
)

router = APIRouter(
    prefix="/pickup-locations",
    tags=["Shiprocket Pickup Locations"],
)


@router.get(
    "",
    response_model=PickupLocationListResponse,
    summary="List pickup locations",
    description="All pickup addresses (boutique stores / warehouses) registered in the Shiprocket account.",
)
async def list_pickup_locations():
    return await shiprocket_pickup_controller.list_pickup_locations()


@router.post(
    "",
    response_model=AddPickupLocationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a pickup location",
    description="Registers a new pickup address in Shiprocket. `pickup_location` must be unique; it is the name used later when creating orders.",
)
async def add_pickup_location(request: AddPickupLocationRequest):
    return await shiprocket_pickup_controller.add_pickup_location(request)
