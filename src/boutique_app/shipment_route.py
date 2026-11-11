"""A boutique's courier quotes and shipments.

/boutiques/{id}/quotes, /shipments...  what the CRM calls for a boutique. No partner is named:
                                        a courier option is an opaque quote_id.
/staff/shipments                        Scaleezy staff: every boutique's shipments, with partners.
"""
from datetime import date
from typing import Annotated, List, Optional
from fastapi import APIRouter, Path, Query, status
from src.boutique_app.shipment_controller import shipment_controller
from src.boutique_app.shipment_schemas import (
    BookIn, FailedDeliveryIn, QuoteList, QuoteQueryIn, RemittanceReport, ShipmentIds, ShipmentView,
    StaffShipmentList,
)
from src.logistics_app.schemas import ShipmentAddress

BOUTIQUE_ID = Path(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$",
                   description="The CRM's ID for the boutique (never changes)")

router = APIRouter(tags=["Boutique shipments"])


@router.get("/boutiques/{boutique_id}/quotes", response_model=QuoteList,
            summary="Courier options from the boutique's ready pickup (free)")
async def quotes(query: Annotated[QuoteQueryIn, Query()], boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.quotes(boutique_id, query)


@router.post(
    "/boutiques/{boutique_id}/shipments", response_model=ShipmentView, status_code=status.HTTP_201_CREATED,
    summary="Book a courier option (charged)",
    description="⚠️ Charged by the partner. Sent once per order number; a timeout answers 504 with the shipment "
                "as UNKNOWN: check it before booking again.",
)
async def book(body: BookIn, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.book(boutique_id, body)


@router.get("/boutiques/{boutique_id}/shipments", response_model=List[ShipmentView],
            summary="The boutique's shipments, newest first")
async def list_shipments(boutique_id: str = BOUTIQUE_ID, order_number: Optional[str] = Query(None, max_length=50)):
    return await shipment_controller.list_shipments(boutique_id, order_number)


@router.post("/boutiques/{boutique_id}/shipments/refresh", response_model=List[ShipmentView],
             summary="Ask the couriers where the boutique's moving parcels are (free)")
async def refresh(body: ShipmentIds, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.refresh(boutique_id, body.ids)


@router.get("/boutiques/{boutique_id}/shipments/{shipment_id}", response_model=ShipmentView, summary="One shipment")
async def get_shipment(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.get(boutique_id, shipment_id)


@router.post("/boutiques/{boutique_id}/shipments/{shipment_id}/check", response_model=ShipmentView,
             summary="Settle a booking whose answer never came")
async def check(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.check(boutique_id, shipment_id)


@router.post("/boutiques/{boutique_id}/shipments/{shipment_id}/cancel", response_model=ShipmentView,
             summary="Cancel a booking the courier has not collected")
async def cancel(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.cancel(boutique_id, shipment_id)


@router.post("/boutiques/{boutique_id}/shipments/{shipment_id}/pickup-request", response_model=ShipmentView,
             summary="Ask the courier again to collect (when needs_pickup_request)")
async def request_pickup(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.request_pickup(boutique_id, shipment_id)


@router.get("/boutiques/{boutique_id}/shipments/{shipment_id}/label", summary="The label PDF (not a partner link)",
            responses={200: {"content": {"application/pdf": {}}}})
async def label(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.label(boutique_id, shipment_id)


@router.get("/boutiques/{boutique_id}/shipments/{shipment_id}/manifest",
            summary="The handover sheet the courier signs at pickup (PDF), when the courier makes one",
            responses={200: {"content": {"application/pdf": {}}}})
async def manifest(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.manifest(boutique_id, shipment_id)


@router.post("/boutiques/{boutique_id}/shipments/{shipment_id}/failed-delivery", response_model=ShipmentView,
             summary="After a failed delivery: try again on a day, or send the parcel back (when can_retry_delivery)")
async def failed_delivery(body: FailedDeliveryIn, shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.failed_delivery(boutique_id, shipment_id, body)


@router.put("/boutiques/{boutique_id}/shipments/{shipment_id}/delivery-address", response_model=ShipmentView,
            summary="Change the delivery address before collection, same PIN code (when can_change_address)")
async def change_address(body: ShipmentAddress, shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.change_address(boutique_id, shipment_id, body)


@router.post("/boutiques/{boutique_id}/shipments/{shipment_id}/paid", response_model=ShipmentView,
             summary="The customer paid: stop collecting cash on delivery (when can_mark_paid)")
async def mark_paid(shipment_id: int, boutique_id: str = BOUTIQUE_ID):
    return await shipment_controller.mark_paid(boutique_id, shipment_id)


@router.get("/staff/remittances/{day}", response_model=RemittanceReport,
            summary="A day's COD payout matched to boutiques (staff)")
async def remittance(day: date):
    return await shipment_controller.remittance(day)


@router.get("/staff/shipments", response_model=StaffShipmentList,
            summary="Every boutique's shipments, with the partners (staff)")
async def staff_list(boutique_id: Optional[str] = Query(None, max_length=64),
                     status_: Optional[str] = Query(None, alias="status", max_length=20)):
    return await shipment_controller.staff_list(boutique_id, status_)
