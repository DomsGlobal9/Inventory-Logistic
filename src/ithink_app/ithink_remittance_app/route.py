from datetime import date
from typing import Annotated
from fastapi import APIRouter, Query
from src.ithink_app.ithink_remittance_app.controller import ithink_remittance_controller
from src.ithink_app.ithink_remittance_app.schemas import RemittanceDetailsResponse, RemittanceListResponse

# COD payouts: what iThink collected from customers and paid to the merchant on a date.
router = APIRouter(prefix="/remittances", tags=["iThink Remittance"])

DateQuery = Annotated[date, Query(alias="date", description="Remittance date (YYYY-MM-DD)")]


@router.get("", response_model=RemittanceListResponse, summary="COD remittance summary for a date")
async def list_remittances(day: DateQuery):
    return await ithink_remittance_controller.list_remittances(day)


@router.get("/details", response_model=RemittanceDetailsResponse, summary="Shipments paid out in a date's remittance")
async def remittance_details(day: DateQuery):
    return await ithink_remittance_controller.remittance_details(day)
