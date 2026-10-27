from typing import List, Optional
from pydantic import BaseModel, Field


class PostOfficeDetail(BaseModel):
    name: str = Field(..., description="Post Office branch name")
    branch_type: Optional[str] = Field(None, description="Branch Type (e.g. HO, SO, BO)")
    delivery_status: Optional[str] = Field(None, description="Delivery or Non-Delivery status")
    circle: Optional[str] = Field(None, description="Postal Circle")
    district: Optional[str] = Field(None, description="District name")
    division: Optional[str] = Field(None, description="Postal Division")
    region: Optional[str] = Field(None, description="Postal Region")
    block: Optional[str] = Field(None, description="Administrative Block / Taluk")
    state: Optional[str] = Field(None, description="State name")
    country: Optional[str] = Field("India", description="Country name")
    pincode: Optional[str] = Field(None, description="Postal PIN code")
    latitude: Optional[str] = Field(None, description="Latitude coordinate")
    longitude: Optional[str] = Field(None, description="Longitude coordinate")


class PostalCodeResponse(BaseModel):
    pincode: str = Field(..., description="6-digit postal PIN code")
    state: Optional[str] = Field(None, description="State name")
    district: Optional[str] = Field(None, description="Primary district name")
    country: Optional[str] = Field("India", description="Country name")
    block: Optional[str] = Field(None, description="Primary administrative block or taluk (internal source)")
    blocks: Optional[List[str]] = Field(None, description="List of administrative blocks / taluks (internal source)")
    state_lgd: Optional[str] = Field(None, description="State Local Government Directory (LGD) code (internal source)")
    district_lgd: Optional[str] = Field(None, description="District Local Government Directory (LGD) code (internal source)")
    districts: Optional[List[str]] = Field(None, description="All associated district names if PIN spans multiple districts")
    total_offices: Optional[int] = Field(None, description="Total post office branches found")
    post_offices: Optional[List[PostOfficeDetail]] = Field(None, description="Detailed list of branch post offices")
    message: Optional[str] = Field(None, description="Informational message from source")
    source: str = Field(..., description="Source of the data: 'internal' or 'external'")
