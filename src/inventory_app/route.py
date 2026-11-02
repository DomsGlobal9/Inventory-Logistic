from typing import Annotated, Optional
from fastapi import APIRouter, BackgroundTasks, Body, Path, Query, Request
from src.inventory_app.controller import inventory_controller
from src.inventory_app.schemas import (
    CashCollectedRequest, EventsAccepted, ParcelList, ParcelState, ParcelView, PickupMapping,
    PickupMappingRequest, Shop, ShopSwitchRequest,
)

router = APIRouter(prefix="/inventory", tags=["ScaleEzy Inventory"])

ClientId = Annotated[str, Path(min_length=1, max_length=100, description="Inventory's clientId for the shop")]
ParcelId = Annotated[str, Path(min_length=1, max_length=100)]


# ---------- Inventory → us ----------

@router.post(
    "/events",
    response_model=EventsAccepted,
    summary="Receive parcel events from Inventory",
    description=(
        "Inventory's signed delivery (x-inventory-timestamp, x-inventory-signature, x-inventory-delivery-id). "
        "Each event is stored once by its `id`; a repeat is accepted and ignored. Answers 2xx as soon as the batch "
        "is stored, then books the courier for each new parcel (their note, section 3). 401 = bad signature."
    ),
)
async def receive_events(request: Request, background: BackgroundTasks):
    return await inventory_controller.receive_events(request, background)


# ---------- Shops ----------

@router.get("/shops", response_model=list[Shop], summary="Shops we know (switched on or off)")
async def list_shops():
    return await inventory_controller.list_shops()


@router.put("/shops/{client_id}", response_model=Shop, summary="Switch Logistics on for a shop (in Inventory)")
async def switch_on(client_id: ClientId, request: Annotated[Optional[ShopSwitchRequest], Body()] = None):
    return await inventory_controller.switch_shop(client_id, True, request.name if request else None)


@router.delete(
    "/shops/{client_id}", response_model=Shop,
    summary="Switch Logistics off for a shop (in Inventory)",
    description="Inventory refuses our updates for this shop's parcels from then on: finish them first.",
)
async def switch_off(client_id: ClientId):
    return await inventory_controller.switch_shop(client_id, False)


@router.get("/shops/{client_id}/pickups", response_model=list[PickupMapping], summary="The shop's store → pickup map")
async def list_pickups(client_id: ClientId):
    return await inventory_controller.list_pickups(client_id)


@router.put(
    "/shops/{client_id}/pickups/{location_id}", response_model=PickupMapping,
    summary="Map one of the shop's stores to a partner pickup address",
    description="`location_id` is Inventory's `pickup.location_id`. Give the Shiprocket pickup location name, "
                "the iThink warehouse ID, or both: the cheapest courier is chosen from the partners given.",
)
async def map_pickup(client_id: ClientId, location_id: Annotated[str, Path(min_length=1, max_length=100)],
                     request: PickupMappingRequest):
    return await inventory_controller.map_pickup(client_id, location_id, request)


# ---------- Products (read from Inventory) ----------

@router.get("/shops/{client_id}/products/search", summary="Search the shop's products (autocomplete)")
async def search_products(client_id: ClientId, q: Annotated[str, Query(min_length=2, max_length=100)],
                          limit: Annotated[int, Query(ge=1, le=25)] = 10):
    return await inventory_controller.search_products(client_id, q, limit)


@router.get(
    "/shops/{client_id}/products",
    summary="Several products by SKU, or every product of the shop",
    description=(
        "With `skus`: those products (up to 50), plus `not_found`. Without `skus`: every active product of the shop, "
        "`limit` a page in SKU order, as `{products, next_cursor}`; pass `next_cursor` back as `cursor` for the next "
        "page (null on the last). `updated_since` lists only products changed after it."
    ),
)
async def get_products(
    client_id: ClientId,
    skus: Annotated[Optional[str], Query(description="Comma-separated SKUs; leave out for every product")] = None,
    location_id: Optional[str] = None,
    cursor: Annotated[Optional[str], Query(max_length=200, description="`next_cursor` of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    updated_since: Annotated[Optional[str], Query(description="ISO date-time, e.g. 2026-11-01T00:00:00Z")] = None,
):
    return await inventory_controller.products(client_id, skus, location_id, cursor, limit, updated_since)


# {sku:path}: a SKU may contain "/" (sent as %2F, which the server decodes before routing).
@router.get("/shops/{client_id}/products/{sku:path}", summary="One product by SKU")
async def get_product(client_id: ClientId, sku: Annotated[str, Path(min_length=1, max_length=100)],
                      location_id: Optional[str] = None):
    return await inventory_controller.product(client_id, sku, location_id)


# ---------- Parcels ----------

@router.get("/parcels", response_model=ParcelList, summary="Parcels from Inventory, newest first")
async def list_parcels(client_id: Optional[str] = None, state: Optional[ParcelState] = None,
                       limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    return await inventory_controller.list_parcels(client_id, state, limit, offset)


@router.get("/parcels/{parcel_id}", response_model=ParcelView, summary="One parcel, with Inventory's payload")
async def get_parcel(parcel_id: ParcelId):
    return await inventory_controller.get_parcel(parcel_id)


@router.post(
    "/parcels/{parcel_id}/book-again", response_model=ParcelView,
    summary="Book a parcel again after fixing its problem (charged)",
    description=(
        "⚠️ The partner charges its wallet. Parcels are booked by themselves when they arrive; this is only for one "
        "that needed attention (e.g. its store was not mapped yet), once the problem is fixed."
    ),
)
async def book_again(parcel_id: ParcelId):
    return await inventory_controller.book_again(parcel_id)


@router.post(
    "/parcels/{parcel_id}/cash", response_model=ParcelView,
    summary="Cash on delivery received: tell Inventory",
    description="Sends `cod_collected` (₹) once the money has reached us (their note, section 4). "
                "Inventory records it on the order once per parcel.",
)
async def record_cash(parcel_id: ParcelId, request: CashCollectedRequest):
    return await inventory_controller.record_cash(parcel_id, request)
