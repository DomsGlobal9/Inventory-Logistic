from typing import Optional
from pydantic import BaseModel, Field


class AssignAwbRequest(BaseModel):
    shipment_id: int = Field(..., ge=1, description="Shiprocket shipment ID (returned by Create order)", examples=[16090281])
    courier_id: Optional[int] = Field(None, ge=1, description="courier_company_id from serviceability; empty = Shiprocket's choice", examples=[10])


class AssignAwbResponse(BaseModel):
    assigned: bool
    shipment_id: int
    order_id: Optional[int] = None
    awb_code: Optional[str] = None
    courier_id: Optional[int] = None
    courier_name: Optional[str] = None
    pickup_scheduled_date: Optional[str] = None
    message: str


class ShipmentRef(BaseModel):
    shipment_id: int = Field(..., ge=1, description="Shiprocket shipment ID of a booked shipment (has an AWB)", examples=[16090281])


class PickupResponse(BaseModel):
    scheduled: bool = Field(..., description="True when Shiprocket accepted the pickup request")
    pickup_scheduled_date: Optional[str] = None
    message: str


class LabelResponse(BaseModel):
    created: bool
    label_url: Optional[str] = Field(None, description="Label PDF at Shiprocket")
    message: str
