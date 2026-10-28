from typing import Annotated
from fastapi import APIRouter, Query
from src.shiprocket_app.shiprocket_serviceability_app.controller import shiprocket_serviceability_controller
from src.shiprocket_app.shiprocket_serviceability_app.schemas import ServiceabilityQuery, ServiceabilityResponse

router = APIRouter(
    prefix="/serviceability",
    tags=["Shiprocket Serviceability"],
)


@router.get(
    "",
    response_model=ServiceabilityResponse,
    summary="Check courier serviceability and rates",
    description=(
        "Lists couriers that can deliver between two PIN codes, with rates and estimated delivery. "
        "Pass either `order_id`, or `cod` + `weight`. Read-only: nothing is booked or charged."
    ),
)
async def check_serviceability(query: Annotated[ServiceabilityQuery, Query()]):
    return await shiprocket_serviceability_controller.check_serviceability(query)
