from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


class ServiceabilityQuery(BaseModel):
    pickup_postcode: str = Field(..., pattern=r"^\d{6}$", description="PIN code the parcel is picked up from (boutique)", examples=["500001"])
    delivery_postcode: str = Field(..., pattern=r"^\d{6}$", description="Customer's PIN code", examples=["560001"])
    order_id: Optional[int] = Field(None, description="Existing Shiprocket order ID. When given, cod and weight are not needed")
    cod: Optional[bool] = Field(None, description="true = Cash on Delivery, false = Prepaid. Required without order_id")
    weight: Optional[float] = Field(None, gt=0, description="Shipment weight in kg. Required without order_id", examples=[0.5])
    length: Optional[float] = Field(None, gt=0, description="Length in cm")
    breadth: Optional[float] = Field(None, gt=0, description="Breadth in cm")
    height: Optional[float] = Field(None, gt=0, description="Height in cm")
    declared_value: Optional[float] = Field(None, ge=0, description="Order value in ₹. Required when is_return is true")
    mode: Optional[Literal["Surface", "Air"]] = Field(None, description="Filter couriers by travel mode")
    is_return: bool = Field(False, description="Check serviceability for a return (customer → boutique)")
    qc_check: bool = Field(False, description="Only QC-enabled couriers (returns only)")
    only_local: bool = Field(False, description="Only hyperlocal (same-city) couriers")
    couriers_type: bool = Field(False, description="Only document couriers")

    @model_validator(mode="after")
    def check_conditional_fields(self):
        if self.order_id is None and (self.cod is None or self.weight is None):
            raise ValueError("Provide either order_id, or both cod and weight")
        if self.is_return and self.declared_value is None:
            raise ValueError("declared_value is required when is_return is true")
        if self.qc_check and not self.is_return:
            raise ValueError("qc_check can only be used when is_return is true")
        return self


class CourierOption(BaseModel):
    courier_company_id: int = Field(..., description="Use this ID later to assign the courier (generate AWB)")
    courier_name: str
    rate: Optional[float] = Field(None, description="Total charge in ₹ as quoted by Shiprocket")
    freight_charge: Optional[float] = None
    cod_charges: Optional[float] = None
    coverage_charges: Optional[float] = None
    other_charges: Optional[float] = None
    rto_charges: Optional[float] = Field(None, description="Charge if the parcel is returned to origin")
    estimated_delivery_days: Optional[int] = None
    etd: Optional[str] = Field(None, description="Estimated delivery date, e.g. 'Jul 01, 2024'")
    etd_hours: Optional[int] = None
    mode: Optional[str] = Field(None, description="Surface or Air")
    cod_available: Optional[bool] = None
    is_hyperlocal: Optional[bool] = None
    min_weight: Optional[float] = None
    charge_weight: Optional[float] = Field(None, description="Weight Shiprocket will bill for (kg)")
    rating: Optional[float] = None
    delivery_performance: Optional[float] = None
    pickup_performance: Optional[float] = None
    rto_performance: Optional[float] = None
    tracking_performance: Optional[float] = None
    cutoff_time: Optional[str] = Field(None, description="Pickup cutoff time")
    zone: Optional[str] = None
    is_recommended: bool = False


class BlockedCourier(BaseModel):
    courier_company_id: Optional[int] = None
    courier_name: Optional[str] = None
    block_reason: Optional[str] = None


class ServiceabilityResponse(BaseModel):
    serviceable: bool = Field(..., description="Whether at least one courier can deliver")
    pickup_postcode: str
    delivery_postcode: str
    currency: Optional[str] = "INR"
    total_couriers: int
    recommended_courier_id: Optional[int] = Field(None, description="Courier recommended by Shiprocket")
    cheapest_courier_id: Optional[int] = None
    fastest_courier_id: Optional[int] = None
    couriers: List[CourierOption] = Field(..., description="Available couriers, cheapest first")
    blocked_couriers: List[BlockedCourier] = []
    message: str
