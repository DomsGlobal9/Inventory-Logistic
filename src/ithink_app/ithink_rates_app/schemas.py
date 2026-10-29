from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ZoneRateQuery(BaseModel):
    from_pincode: str = Field(..., pattern=r"^\d{6}$", description="Pickup PIN code", examples=["500001"])
    weight: float = Field(..., gt=0, le=10, description="Weight in kg (max 10)", examples=[0.5])
    length: Optional[float] = Field(None, gt=0, le=1000, description="cm")
    width: Optional[float] = Field(None, gt=0, le=1000, description="cm")
    height: Optional[float] = Field(None, gt=0, le=1000, description="cm")
    payment: Literal["prepaid", "cod"] = "prepaid"
    order_type: Literal["forward", "reverse"] = "forward"
    service_type: Optional[Literal["air", "surface"]] = None
    product_mrp: float = Field(..., gt=0, description="Order value in ₹ (needed for COD fees)", examples=[1499])


class PincodeCourier(BaseModel):
    courier: str
    prepaid: bool
    cod: bool
    pickup: bool
    district: Optional[str] = None
    state_code: Optional[str] = None
    sort_code: Optional[str] = None


class PincodeCheckResponse(BaseModel):
    pincode: str
    serviceable: bool
    couriers: List[PincodeCourier]
    message: Optional[str] = None


class CourierZoneRates(BaseModel):
    courier: str
    rates: Dict[str, Optional[float]] = Field(..., description="Zone letter → price in ₹ (null when the courier has no rate for that zone)")


class ZoneRateResponse(BaseModel):
    from_pincode: str
    zones: List[str] = Field(..., description="Zone letters, e.g. A (within city) … E/F (special areas)")
    couriers: List[CourierZoneRates]
