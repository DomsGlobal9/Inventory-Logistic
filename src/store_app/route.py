"""Shops' stores.

/inventory/shops/{client_id}/stores   Inventory's server: send a store, read where each one stands
/staff/stores                         ScaleEzy staff: the few a person has to look at
"""
from typing import Annotated, List, Literal
from fastapi import APIRouter, BackgroundTasks, HTTPException, Path
from src.store_app.registration import registration_on
from src.store_app.schemas import AskShop, By, Retry, StaffStore, StaffStoreList, StoreClosed, StoreIn, StoreView
from src.store_app.services import StoreError, store_service

router = APIRouter()
shop = APIRouter(prefix="/inventory/shops/{client_id}/stores", tags=["Shops' stores"])
staff = APIRouter(prefix="/staff/stores", tags=["Staff: shops' stores"])
ClientId = Annotated[str, Path(min_length=1, max_length=100)]
LocationId = Annotated[str, Path(min_length=1, max_length=100, description="Inventory's store ID (pickup.location_id)")]


async def _call(work):
    try:
        return await work
    except StoreError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc


@shop.get("", response_model=List[StoreView], summary="Where each store stands")
async def list_stores(client_id: ClientId):
    return await _call(store_service.list_stores(client_id))


@shop.put("/{location_id}", response_model=StoreView, summary="Send a store's details; its address is registered with the couriers by itself (free)",
          description="Safe to send again: the same details change nothing. 400 says in words what has to be corrected.")
async def put_store(client_id: ClientId, location_id: LocationId, body: StoreIn, background: BackgroundTasks):
    view, address_id = await _call(store_service.put(client_id, location_id, body.model_dump()))
    if address_id:
        background.add_task(store_service.start, address_id)
    return view


@shop.delete("/{location_id}", response_model=StoreClosed, summary="The store was closed: nothing is collected from it any more")
async def close_store(client_id: ClientId, location_id: LocationId):
    return await _call(store_service.close(client_id, location_id))


@staff.get("", response_model=StaffStoreList, summary="Store addresses: those with something to do, waiting, ready, or all")
async def staff_list(show: Literal["todo", "waiting", "ready", "all"] = "todo"):
    return {"registration_on": await registration_on(), "stores": await _call(store_service.staff_list(show))}


@staff.post("/{address_id}/retry", response_model=StaffStore, summary="Register it again with the partners that do not have it (free)")
async def retry(address_id: int, body: Retry):
    ids = (body.ithink_state_id, body.ithink_city_id) if body.ithink_state_id and body.ithink_city_id else None
    return await _call(store_service.retry(address_id, ids))


@staff.post("/{address_id}/refresh", response_model=StaffStore, summary="Ask the partners now whether it is approved")
async def refresh(address_id: int, body: By):
    return await _call(store_service.refresh(address_id))


@staff.post("/{address_id}/phone-verified", response_model=StaffStore, summary="Its phone was verified in Shiprocket's panel")
async def phone_verified(address_id: int, body: By):
    return await _call(store_service.phone_is_verified(address_id))


@staff.post("/{address_id}/ask-shop", response_model=StaffStore, summary="Ask the shop to correct it; the shop reads the reason")
async def ask_shop(address_id: int, body: AskShop):
    return await _call(store_service.ask_the_shop(address_id, body.reason))


router.include_router(shop)
router.include_router(staff)
