from typing import Annotated
from fastapi import APIRouter, Path, Query, status
from src.config.ithink_config import INDIA_COUNTRY_ID
from src.ithink_app.ithink_warehouse_app.controller import ithink_warehouse_controller
from src.ithink_app.ithink_warehouse_app.schemas import (
    AddWarehouseRequest,
    AddWarehouseResponse,
    CityListResponse,
    StateListResponse,
    Warehouse,
    WarehouseListQuery,
    WarehouseListResponse,
)

# /ithink/states, /ithink/cities, /ithink/warehouses
router = APIRouter(tags=["iThink Warehouses & Locations"])


@router.get("/states", response_model=StateListResponse, summary="States (for adding a warehouse)")
async def list_states(country_id: Annotated[int, Query(ge=1, description="India = 101")] = INDIA_COUNTRY_ID):
    return await ithink_warehouse_controller.list_states(country_id)


@router.get("/cities", response_model=CityListResponse, summary="Cities of a state")
async def list_cities(state_id: Annotated[int, Query(ge=1, description="State ID from /ithink/states")]):
    return await ithink_warehouse_controller.list_cities(state_id)


@router.get(
    "/warehouses",
    response_model=WarehouseListResponse,
    summary="List warehouses",
    description="Every warehouse of the iThink account (approved first, newest first), paged here. `search` matches name, PIN, city, state or ID.",
)
async def list_warehouses(query: Annotated[WarehouseListQuery, Query()]):
    return await ithink_warehouse_controller.list_warehouses(query)


@router.get("/warehouses/{warehouse_id}", response_model=Warehouse, summary="Get a warehouse")
async def get_warehouse(warehouse_id: Annotated[int, Path(ge=1)]):
    return await ithink_warehouse_controller.get_warehouse(warehouse_id)


@router.post(
    "/warehouses",
    response_model=AddWarehouseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a warehouse (pickup / return address)",
    description="Free. iThink approves new warehouses before they can be used for orders.",
)
async def add_warehouse(request: AddWarehouseRequest):
    return await ithink_warehouse_controller.add_warehouse(request)
