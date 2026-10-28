from typing import Annotated
from fastapi import APIRouter, Path, Query
from src.shiprocket_app.shiprocket_shipments_app.controller import shiprocket_shipments_controller
from src.shiprocket_app.shiprocket_shipments_app.schemas import ShipmentDetail, ShipmentListQuery, ShipmentListResponse

router = APIRouter(
    prefix="/shipments",
    tags=["Shiprocket Shipments"],
)


@router.get("", response_model=ShipmentListResponse, summary="List shipments")
async def list_shipments(query: Annotated[ShipmentListQuery, Query()]):
    return await shiprocket_shipments_controller.list_shipments(query)


@router.get("/{shipment_id}", response_model=ShipmentDetail, summary="Shipment details")
async def get_shipment(shipment_id: Annotated[int, Path(..., ge=1, description="Shiprocket shipment ID")]):
    return await shiprocket_shipments_controller.get_shipment(shipment_id)
