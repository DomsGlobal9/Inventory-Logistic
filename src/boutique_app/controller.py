from typing import Any, Dict, List, Optional
from fastapi import BackgroundTasks, HTTPException
from src.boutique_app.schemas import (
    ApproveIn, BookingPickup, Boutique, BoutiqueIn, ImportIn, PickupEdit, PickupIn, PickupView, RejectIn, RetryIn,
    StaffPickupList, StaffPickupView,
)
from src.boutique_app.services import BoutiqueService, PickupError, boutique_service, partner_states

BOUTIQUE_FIELDS = set(PickupView.model_fields)


def boutique_view(row: Dict[str, Any]) -> PickupView:
    # Built from the boutique's own fields only, so nothing about a partner can slip through.
    return PickupView(**{k: v for k, v in row.items() if k in BOUTIQUE_FIELDS})


def staff_view(row: Dict[str, Any]) -> StaffPickupView:
    return StaffPickupView(**row, partners=partner_states(row))


class BoutiqueController:
    def __init__(self, service: BoutiqueService = boutique_service):
        self.service = service

    async def _call(self, task):
        try:
            return await task
        except PickupError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)

    # ---------- The boutique's side ----------

    async def set_boutique(self, boutique_id: str, body: BoutiqueIn) -> Boutique:
        return Boutique(**await self._call(self.service.set_boutique(boutique_id, body.name)))

    async def list_pickups(self, boutique_id: str, include_retired: bool) -> List[PickupView]:
        return [boutique_view(r) for r in await self._call(self.service.list_pickups(boutique_id, include_retired))]

    async def add_pickup(self, boutique_id: str, body: PickupIn, background: BackgroundTasks) -> PickupView:
        return self._started(await self._call(self.service.add_pickup(boutique_id, body)), background)

    def _started(self, row: Dict[str, Any], background: BackgroundTasks) -> PickupView:
        """Answer now; the couriers are asked afterwards (when addresses are registered by themselves)."""
        background.add_task(self.service.start, row)
        return boutique_view(row)

    async def edit_pickup(self, boutique_id: str, pickup_id: int, body: PickupEdit, background: BackgroundTasks) -> PickupView:
        return self._started(await self._call(self.service.edit_pickup(boutique_id, pickup_id, body)), background)

    async def remove_pickup(self, boutique_id: str, pickup_id: int) -> None:
        await self._call(self.service.remove_pickup(boutique_id, pickup_id))

    async def set_default(self, boutique_id: str, pickup_id: int) -> PickupView:
        return boutique_view(await self._call(self.service.set_default(boutique_id, pickup_id)))

    async def booking_pickup(self, boutique_id: str, pickup_id: Optional[int]) -> BookingPickup:
        return BookingPickup(**await self._call(self.service.booking_pickup(boutique_id, pickup_id)))

    # ---------- Scaleezy staff ----------

    async def staff_list(self, status: Optional[str], boutique_id: Optional[str]) -> StaffPickupList:
        rows = await self._call(self.service.staff_list(status, boutique_id))
        return StaffPickupList(total=len(rows), pickups=[staff_view(r) for r in rows])

    async def staff_get(self, pickup_id: int) -> StaffPickupView:
        return staff_view(await self._call(self.service.staff_get(pickup_id)))

    async def approve(self, pickup_id: int, body: ApproveIn) -> StaffPickupView:
        return staff_view(await self._call(self.service.approve(
            pickup_id, body.by, body.ithink_state_id, body.ithink_city_id)))

    async def reject(self, pickup_id: int, body: RejectIn) -> StaffPickupView:
        return staff_view(await self._call(self.service.reject(pickup_id, body.by, body.reason)))

    async def retry(self, pickup_id: int, body: RetryIn) -> StaffPickupView:
        return staff_view(await self._call(self.service.retry(pickup_id, body.ithink_state_id, body.ithink_city_id)))

    async def refresh(self, pickup_id: int) -> StaffPickupView:
        return staff_view(await self._call(self.service.refresh(pickup_id)))

    async def import_pickup(self, boutique_id: str, body: ImportIn) -> StaffPickupView:
        return staff_view(await self._call(self.service.import_pickup(boutique_id, body)))


boutique_controller = BoutiqueController()
