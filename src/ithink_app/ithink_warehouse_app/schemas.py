from typing import List, Optional
from pydantic import BaseModel, Field
from src.config.ithink_config import INDIA_COUNTRY_ID
from src.shiprocket_app.shiprocket_schemas import Pagination


class State(BaseModel):
    id: int
    name: str


class StateListResponse(BaseModel):
    country_id: int
    total: int
    states: List[State]


class City(BaseModel):
    id: int
    name: str


class CityListResponse(BaseModel):
    state_id: int
    total: int
    cities: List[City]


class Warehouse(BaseModel):
    id: Optional[int] = Field(None, description="Warehouse ID (pickup_address_id / return_address_id when creating orders)")
    company_name: Optional[str] = None
    mobile: Optional[str] = None
    address1: Optional[str] = None
    address2: Optional[str] = None
    pincode: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    status: Optional[str] = Field(None, description="approved / pending")


class WarehouseListQuery(BaseModel):
    page: int = Field(1, ge=1)
    per_page: int = Field(10, ge=1, le=100)
    search: Optional[str] = Field(None, description="Name, PIN code, city or ID")


class WarehouseListResponse(BaseModel):
    warehouses: List[Warehouse]
    pagination: Pagination


class AddWarehouseRequest(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=100, examples=["Scaleezy Boutique"])
    address1: str = Field(..., min_length=3, description="Flat / shop / building", examples=["Shop 12, MG Road"])
    address2: Optional[str] = Field(None, description="Landmark", examples=["Near City Mall"])
    mobile: str = Field(..., pattern=r"^\d{10}$", examples=["9876543210"])
    pincode: str = Field(..., pattern=r"^\d{6}$", examples=["500001"])
    city_id: int = Field(..., ge=1, description="From GET /ithink/cities", examples=[4492])
    state_id: int = Field(..., ge=1, description="From GET /ithink/states", examples=[36])
    country_id: int = Field(INDIA_COUNTRY_ID, ge=1, description="India = 101")
    gps: Optional[str] = Field(None, description="\"latitude,longitude\"", examples=["17.3850,78.4867"])


class AddWarehouseResponse(BaseModel):
    success: bool
    warehouse_id: Optional[int] = None
    message: str
