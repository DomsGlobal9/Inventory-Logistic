from typing import Annotated
from fastapi import APIRouter, Query
from src.logistics_app.controller import logistics_controller
from src.logistics_app.schemas import BookShipmentRequest, BookShipmentResponse, QuoteQuery, QuoteResponse

router = APIRouter(
    prefix="/logistics",
    tags=["Logistics (all providers)"],
)


@router.get(
    "/quotes",
    response_model=QuoteResponse,
    summary="Compare courier rates across all providers",
    description=(
        "Asks every enabled provider at the same time (each with a time limit) and returns one list, cheapest first. "
        "`providers` shows how each one answered (ok / timeout / error). Read-only: nothing is booked or charged."
    ),
)
async def get_quotes(query: Annotated[QuoteQuery, Query()]):
    return await logistics_controller.get_quotes(query)


@router.post(
    "/shipments",
    response_model=BookShipmentResponse,
    summary="Book the chosen courier (charged)",
    description=(
        "⚠️ Creates the order with the quote's partner and books that courier; the partner charges its wallet. "
        "Shiprocket: create order (free) → assign AWB. iThink: create order (books the AWB). "
        "`booked: false` means the order exists with the partner but no courier was assigned (see `message`)."
    ),
)
async def book_shipment(request: BookShipmentRequest):
    return await logistics_controller.book(request)
