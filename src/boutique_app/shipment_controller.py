from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from fastapi.responses import Response
from src.boutique_app.services import PickupError
from src.boutique_app.shipment_schemas import (
    BOOKED, BookIn, FailedDeliveryIn, QuoteList, QuoteQueryIn, RemittanceReport, ShipmentView, StaffShipmentList,
    StaffShipmentView,
)
from src.boutique_app.shipments import CANCELLABLE, LABEL_STATUSES, ShipmentError, ShipmentService, shipment_service
from src.logistics_app.schemas import ShipmentAddress

BOUTIQUE_FIELDS = set(ShipmentView.model_fields)


def _common(row: Dict[str, Any]) -> Dict[str, Any]:
    provider, status = row.get("provider"), row.get("status")
    on_the_way = bool(row.get("awb")) and status in LABEL_STATUSES
    return {
        "needs_pickup_request": provider == "shiprocket" and status == BOOKED and row.get("pickup_requested") is False,
        "has_label": on_the_way,
        "has_manifest": on_the_way and provider == "ithink",
        "can_change_address": provider == "shiprocket" and status in CANCELLABLE and bool(row.get("provider_order_id")),
        "can_mark_paid": provider == "ithink" and on_the_way and row.get("payment") == "cod",
        "can_retry_delivery": provider == "ithink" and status == "FAILED_ATTEMPT",
    }


def shipment_view(row: Dict[str, Any]) -> ShipmentView:
    # Built from the boutique's own fields only, so nothing about a partner can slip through.
    return ShipmentView(**{k: v for k, v in row.items() if k in BOUTIQUE_FIELDS}, **_common(row))


def staff_shipment_view(row: Dict[str, Any]) -> StaffShipmentView:
    return StaffShipmentView(**{**row, **_common(row)})


class ShipmentController:
    def __init__(self, service: ShipmentService = shipment_service):
        self.service = service

    async def _call(self, task):
        try:
            return await task
        except ShipmentError as exc:
            detail: Any = exc.message
            if exc.shipment is not None:
                detail = {"message": exc.message, "shipment": shipment_view(exc.shipment).model_dump(mode="json")}
            raise HTTPException(status_code=exc.status, detail=detail)
        except PickupError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)

    async def quotes(self, boutique_id: str, query: QuoteQueryIn) -> QuoteList:
        return QuoteList(**await self._call(self.service.quotes(boutique_id, query)))

    async def book(self, boutique_id: str, body: BookIn) -> ShipmentView:
        return shipment_view(await self._call(self.service.book(boutique_id, body)))

    async def list_shipments(self, boutique_id: str, order_number: Optional[str]) -> List[ShipmentView]:
        return [shipment_view(r) for r in await self._call(self.service.list_shipments(boutique_id, order_number))]

    async def get(self, boutique_id: str, shipment_id: int) -> ShipmentView:
        return shipment_view(await self._call(self.service.own(boutique_id, shipment_id)))

    async def check(self, boutique_id: str, shipment_id: int) -> ShipmentView:
        return shipment_view(await self._call(self.service.check(boutique_id, shipment_id)))

    async def cancel(self, boutique_id: str, shipment_id: int) -> ShipmentView:
        return shipment_view(await self._call(self.service.cancel(boutique_id, shipment_id)))

    async def request_pickup(self, boutique_id: str, shipment_id: int) -> ShipmentView:
        return shipment_view(await self._call(self.service.request_pickup(boutique_id, shipment_id)))

    async def label(self, boutique_id: str, shipment_id: int) -> Response:
        pdf = await self._call(self.service.label(boutique_id, shipment_id))
        return Response(content=pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="label-{shipment_id}.pdf"'})

    async def manifest(self, boutique_id: str, shipment_id: int) -> Response:
        pdf = await self._call(self.service.manifest(boutique_id, shipment_id))
        return Response(content=pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="handover-{shipment_id}.pdf"'})

    async def failed_delivery(self, boutique_id: str, shipment_id: int, body: FailedDeliveryIn) -> ShipmentView:
        return shipment_view(await self._call(self.service.failed_delivery(boutique_id, shipment_id, body)))

    async def change_address(self, boutique_id: str, shipment_id: int, body: ShipmentAddress) -> ShipmentView:
        return shipment_view(await self._call(self.service.change_address(boutique_id, shipment_id, body)))

    async def mark_paid(self, boutique_id: str, shipment_id: int) -> ShipmentView:
        return shipment_view(await self._call(self.service.mark_paid(boutique_id, shipment_id)))

    async def remittance(self, day) -> RemittanceReport:
        return RemittanceReport(**await self._call(self.service.remittance(day)))

    async def refresh(self, boutique_id: str, ids: Optional[List[int]]) -> List[ShipmentView]:
        return [shipment_view(r) for r in await self._call(self.service.refresh(boutique_id, ids))]

    async def staff_list(self, boutique_id: Optional[str], status: Optional[str]) -> StaffShipmentList:
        rows = await self._call(self.service.staff_list(boutique_id, status))
        return StaffShipmentList(total=len(rows), shipments=[staff_shipment_view(r) for r in rows])


shipment_controller = ShipmentController()
