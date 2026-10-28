from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class AddPickupLocationRequest(BaseModel):
    pickup_location: str = Field(..., min_length=1, max_length=36, description="Unique nickname for the location, e.g. the boutique name", examples=["Boutique Main Store"])
    name: str = Field(..., min_length=1, description="Shipper's (contact person's) name", examples=["Priya Sharma"])
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", description="Shipper's email", examples=["store@example.com"])
    phone: str = Field(..., pattern=r"^\d{10}$", description="10-digit mobile number", examples=["9876543210"])
    address: str = Field(..., min_length=1, max_length=80, description="Address line 1 (include house / shop / road number). Max 80 characters", examples=["Shop 12, MG Road"])
    address_2: Optional[str] = Field(None, description="Address line 2", examples=["Near City Mall"])
    city: str = Field(..., min_length=1, examples=["Bengaluru"])
    state: str = Field(..., min_length=1, examples=["Karnataka"])
    country: str = Field("India", min_length=1, examples=["India"])
    pin_code: str = Field(..., pattern=r"^\d{6}$", description="6-digit PIN code", examples=["560001"])
    lat: Optional[float] = Field(None, description="Latitude")
    long: Optional[float] = Field(None, description="Longitude")
    address_type: Optional[str] = Field(None, description="Set to 'vendor' when the address belongs to a different vendor")
    vendor_name: Optional[str] = Field(None, description="Vendor name when address_type is 'vendor'")
    gstin: Optional[str] = Field(None, description="Vendor GSTIN")


class PickupLocation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: Optional[int] = Field(None, description="Shiprocket pickup location ID")
    pickup_location: Optional[str] = Field(None, description="Location nickname (used when creating orders)")
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    address_2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    pin_code: Optional[str] = None
    lat: Optional[str] = None
    long: Optional[str] = None
    status: Optional[int] = Field(None, description="Shiprocket location status code")
    phone_verified: Optional[bool] = Field(None, description="Whether the phone number is verified in Shiprocket")
    is_primary_location: Optional[bool] = None


class PickupLocationListResponse(BaseModel):
    company_name: Optional[str] = None
    total: int = Field(..., description="Number of pickup locations")
    allow_more: Optional[bool] = Field(None, description="Whether more locations can be added")
    pickup_locations: List[PickupLocation]


class AddPickupLocationResponse(BaseModel):
    success: bool
    pickup_id: Optional[int] = Field(None, description="ID of the new pickup location")
    company_name: Optional[str] = None
    pickup_location: PickupLocation
    message: str
