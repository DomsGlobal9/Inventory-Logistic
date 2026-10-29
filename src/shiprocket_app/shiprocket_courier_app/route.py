from fastapi import APIRouter
from src.shiprocket_app.shiprocket_courier_app.controller import shiprocket_courier_controller
from src.shiprocket_app.shiprocket_courier_app.schemas import AssignAwbRequest, AssignAwbResponse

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
