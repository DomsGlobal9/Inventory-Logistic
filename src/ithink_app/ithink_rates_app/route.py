from typing import Annotated
from fastapi import APIRouter, Path, Query
from src.ithink_app.ithink_rates_app.controller import ithink_rates_controller
from src.ithink_app.ithink_rates_app.schemas import PincodeCheckResponse, ZoneRateQuery, ZoneRateResponse

# Courier-wise rates for two PINs are in /logistics/quotes; these are iThink's pincode check and rate card per zone.
router = APIRouter(tags=["iThink Pincode & Rates"])


@router.get(
    "/pincode/{pincode}",
    response_model=PincodeCheckResponse,
    summary="Which iThink couriers serve a PIN code",
    description="Per courier: prepaid delivery, COD and pickup available. Read-only.",
)
async def check_pincode(pincode: Annotated[str, Path(pattern=r"^\d{6}$", description="6-digit PIN code")]):
    return await ithink_rates_controller.check_pincode(pincode)


@router.get(
    "/rates/zones",
    response_model=ZoneRateResponse,
    summary="Rate card by zone",
    description="Price of every courier for each delivery zone (A = within city … E/F = special areas) from one pickup PIN. Read-only.",
)
async def zone_rates(query: Annotated[ZoneRateQuery, Query()]):
    return await ithink_rates_controller.zone_rates(query)
