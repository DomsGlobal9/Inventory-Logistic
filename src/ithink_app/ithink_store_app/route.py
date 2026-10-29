from typing import Annotated, List, Optional
from fastapi import APIRouter, HTTPException, Query, status
from src.ithink_app.ithink_schemas import split_list
from src.ithink_app.ithink_store_app.controller import ithink_store_controller
from src.ithink_app.ithink_store_app.schemas import (
    Platform,
    StoreListResponse,
    StoreOrderDetailsResponse,
    StoreOrderListQuery,
    StoreOrderListResponse,
)

# Stores = sales channels connected to iThink (Shopify, WooCommerce, API …) and the orders they pushed.
router = APIRouter(prefix="/stores", tags=["iThink Stores"])


@router.get("", response_model=StoreListResponse, summary="Connected stores")
async def list_stores(store_id: Annotated[Optional[int], Query(ge=1, description="Only this store")] = None):
    return await ithink_store_controller.list_stores(store_id)


@router.get("/platforms", response_model=List[Platform], summary="Platform IDs used by the store order APIs")
async def list_platforms():
    return ithink_store_controller.list_platforms()


@router.get("/orders", response_model=StoreOrderListResponse, summary="Order numbers a channel pushed in a date range")
async def list_store_orders(query: Annotated[StoreOrderListQuery, Query()]):
    return await ithink_store_controller.list_store_orders(query)


@router.get("/orders/details", response_model=StoreOrderDetailsResponse, summary="Details of a channel's orders")
async def store_order_details(
    platform_id: Annotated[int, Query(ge=1)],
    order_numbers: Annotated[str, Query(min_length=1, description="Comma-separated order numbers")],
):
    numbers = split_list(order_numbers)
    if not numbers:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Give at least one order number")
    return await ithink_store_controller.store_order_details(platform_id, numbers)
