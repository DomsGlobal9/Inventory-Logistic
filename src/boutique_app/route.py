"""Boutiques' pickup addresses.

/boutiques/...      what the CRM calls for a boutique. Answers never name a courier partner.
/staff/pickups/...  Scaleezy staff (the CRM's superadmin): approve, reject, partner details.

Both need the API key, like everything under /api/v1. Only the CRM's server holds it, and it
decides which of the two a person may reach.
"""
from typing import List, Optional
from fastapi import BackgroundTasks, APIRouter, Path, Query, Response, status
from src.boutique_app.controller import boutique_controller
from src.boutique_app.schemas import (
    ApproveIn, BookingPickup, Boutique, BoutiqueIn, ImportIn, PickupEdit, PickupIn, PickupStatus, PickupView,
    RejectIn, RetryIn, StaffPickupList, StaffPickupView,
)

BOUTIQUE_ID = Path(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$",
                   description="The CRM's ID for the boutique (never changes)")

router = APIRouter(tags=["Boutique pickups"])


# ---------- The boutique's side ----------

@router.put("/boutiques/{boutique_id}", response_model=Boutique, summary="Register or rename a boutique")
async def set_boutique(body: BoutiqueIn, boutique_id: str = BOUTIQUE_ID):
    return await boutique_controller.set_boutique(boutique_id, body)


@router.get("/boutiques/{boutique_id}/pickups", response_model=List[PickupView],
            summary="The boutique's pickup addresses and where each stands")
async def list_pickups(boutique_id: str = BOUTIQUE_ID,
                       include_retired: bool = Query(False, description="Also removed and replaced ones")):
    return await boutique_controller.list_pickups(boutique_id, include_retired)


@router.post("/boutiques/{boutique_id}/pickups", response_model=PickupView, status_code=status.HTTP_201_CREATED,
             summary="Add a pickup address",
             description="It waits for Scaleezy's approval (PENDING_APPROVAL); with address registration switched on in Settings it is registered by itself (VERIFYING).")
async def add_pickup(body: PickupIn, background: BackgroundTasks, boutique_id: str = BOUTIQUE_ID):
    return await boutique_controller.add_pickup(boutique_id, body, background)


@router.patch(
    "/boutiques/{boutique_id}/pickups/{pickup_id}", response_model=PickupView,
    summary="Change a pickup address",
    description="A new address or phone on an approved pickup becomes a new version waiting for approval "
                "(returned, with `replaces_id`); the current one keeps working until the new one is READY.",
)
async def edit_pickup(body: PickupEdit, pickup_id: int, background: BackgroundTasks, boutique_id: str = BOUTIQUE_ID):
    return await boutique_controller.edit_pickup(boutique_id, pickup_id, body, background)


@router.delete("/boutiques/{boutique_id}/pickups/{pickup_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Remove a pickup address")
async def remove_pickup(pickup_id: int, boutique_id: str = BOUTIQUE_ID):
    await boutique_controller.remove_pickup(boutique_id, pickup_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/boutiques/{boutique_id}/pickups/{pickup_id}/default", response_model=PickupView,
             summary="Make a ready pickup address the default")
async def set_default(pickup_id: int, boutique_id: str = BOUTIQUE_ID):
    return await boutique_controller.set_default(boutique_id, pickup_id)


@router.get(
    "/boutiques/{boutique_id}/booking-pickup", response_model=BookingPickup,
    summary="Partner IDs for booking from a ready pickup (server to server)",
    description="The default pickup, or `pickup_id`. Only for the CRM's server to book with; never show it to a boutique.",
)
async def booking_pickup(boutique_id: str = BOUTIQUE_ID, pickup_id: Optional[int] = Query(None, ge=1)):
    return await boutique_controller.booking_pickup(boutique_id, pickup_id)


# ---------- Scaleezy staff ----------

@router.get("/staff/pickups", response_model=StaffPickupList, summary="Pickup addresses of every boutique (staff)")
async def staff_list(status: Optional[PickupStatus] = Query(None, description="e.g. PENDING_APPROVAL"),
                     boutique_id: Optional[str] = Query(None, max_length=64)):
    return await boutique_controller.staff_list(status, boutique_id)


@router.get("/staff/pickups/{pickup_id}", response_model=StaffPickupView, summary="One pickup, with its partners (staff)")
async def staff_get(pickup_id: int):
    return await boutique_controller.staff_get(pickup_id)


@router.post("/staff/pickups/{pickup_id}/approve", response_model=StaffPickupView,
             summary="Approve an address: registers it with every partner (free)")
async def approve(body: ApproveIn, pickup_id: int):
    return await boutique_controller.approve(pickup_id, body)


@router.post("/staff/pickups/{pickup_id}/reject", response_model=StaffPickupView,
             summary="Reject an address, with the reason the boutique sees")
async def reject(body: RejectIn, pickup_id: int):
    return await boutique_controller.reject(pickup_id, body)


@router.post("/staff/pickups/{pickup_id}/retry", response_model=StaffPickupView,
             summary="Register with the partners that refused it, after fixing the problem")
async def retry(body: RetryIn, pickup_id: int):
    return await boutique_controller.retry(pickup_id, body)


@router.post("/staff/pickups/{pickup_id}/refresh", response_model=StaffPickupView,
             summary="Ask iThink whether its warehouse is approved now")
async def refresh(pickup_id: int):
    return await boutique_controller.refresh(pickup_id)


@router.post("/staff/boutiques/{boutique_id}/pickups/import", response_model=StaffPickupView,
             status_code=status.HTTP_201_CREATED,
             summary="Record a pickup the CRM registered with the partners itself (one-off move; sends nothing)")
async def import_pickup(body: ImportIn, boutique_id: str = BOUTIQUE_ID):
    return await boutique_controller.import_pickup(boutique_id, body)
