from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from fastapi.responses import Response
from src.boutique_app.services import PickupError
from src.boutique_app.shipment_schemas import (
    BOOKED, BookIn, QuoteList, QuoteQueryIn, ShipmentView, StaffShipmentList, StaffShipmentView,
)
from src.boutique_app.shipments import LABEL_STATUSES, ShipmentError, ShipmentService, shipment_service

BOUTIQUE_FIELDS = set(ShipmentView.model_fields)


def _common(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "needs_pickup_request": row.get("provider") == "shiprocket" and row.get("status") == BOOKED
        and row.get("pickup_requested") is False,
        "has_label": bool(row.get("awb")) and row.get("status") in LABEL_STATUSES,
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

    async def refresh(self, boutique_id: str, ids: Optional[List[int]]) -> List[ShipmentView]:
        return [shipment_view(r) for r in await self._call(self.service.refresh(boutique_id, ids))]

    async def staff_list(self, boutique_id: Optional[str], status: Optional[str]) -> StaffShipmentList:
        rows = await self._call(self.service.staff_list(boutique_id, status))
        return StaffShipmentList(total=len(rows), shipments=[staff_shipment_view(r) for r in rows])


shipment_controller = ShipmentController()
