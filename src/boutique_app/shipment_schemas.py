"""Shapes for a boutique's courier quotes and shipments.

As with pickups: the boutique's views (QuoteOption, ShipmentView) name no partner; a quote is
an opaque quote_id. StaffShipmentView has everything.
"""
from datetime import date, datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from src.logistics_app.schemas import ShipmentAddress, ShipmentItem

BOOKING = "BOOKING"
BOOKED = "BOOKED"
NOT_BOOKED = "NOT_BOOKED"
FAILED = "FAILED"
UNKNOWN = "UNKNOWN"
CANCELLED = "CANCELLED"
# The parcel's journey, as the partners' wording is read (src/inventory_app/partners.py).
JOURNEY = ("PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "FAILED_ATTEMPT",
           "RTO_INITIATED", "RTO_DELIVERED", "LOST")
# Still moving: what tracking asks the partners about.
TRACKED = (BOOKED, "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "FAILED_ATTEMPT", "RTO_INITIATED")


class QuoteQueryIn(BaseModel):
    delivery_postcode: str = Field(..., pattern=r"^\d{6}$", examples=["560038"])
    weight: float = Field(..., gt=0, description="kg")
    length: Optional[float] = Field(None, gt=0)
    breadth: Optional[float] = Field(None, gt=0)
    height: Optional[float] = Field(None, gt=0)
    cod: bool = False
    declared_value: Optional[float] = Field(None, ge=0)
    mode: Optional[Literal["Surface", "Air"]] = None
    pickup_id: Optional[int] = Field(None, ge=1, description="A ready pickup of the boutique; empty = its default")


class QuoteOption(BaseModel):
    quote_id: str = Field(..., description="Book with this; valid for 30 minutes")
    courier_name: str
    rate: Optional[float] = None
    estimated_delivery_days: Optional[int] = None
    etd: Optional[str] = None
    mode: Optional[str] = None
    cod_available: Optional[bool] = None
    recommended: bool = False


class QuoteList(BaseModel):
    serviceable: bool
    pickup_id: int
    pickup_postcode: str
    delivery_postcode: str
    options: List[QuoteOption] = Field(..., description="Cheapest first")
    cheapest_quote_id: Optional[str] = None
    fastest_quote_id: Optional[str] = None
    partial: bool = Field(False, description="Some couriers did not answer in time: more may exist")
    wallet_enabled: bool = Field(False, description="Booking is paid from the boutique's wallet (the option's rate)")
    wallet_available: Optional[float] = Field(None, description="What the wallet has available now (₹), when enabled")


class BookIn(BaseModel):
    """A boutique's order, sent with the quote it chose. Booking is charged."""

    quote_id: str = Field(..., min_length=8, max_length=32)
    order_number: str = Field(..., min_length=1, max_length=50, description="Unique: never sent twice")
    order_date: Optional[date] = None
    customer: ShipmentAddress
    items: List[ShipmentItem] = Field(..., min_length=1, max_length=40)
    payment: Literal["prepaid", "cod"] = "prepaid"
    weight: float = Field(..., gt=0)
    length: float = Field(..., gt=0.5)
    breadth: float = Field(..., gt=0.5)
    height: float = Field(..., gt=0.5)
    shipping_charges: float = Field(0, ge=0)
    discount: float = Field(0, ge=0)
    reseller_name: Optional[str] = Field(None, max_length=100)


class ShipmentView(BaseModel):
    """What a boutique may see of a shipment. No partner, no partner links."""

    id: int
    boutique_id: str
    pickup_id: int
    order_number: str
    status: str
    status_text: Optional[str] = None
    status_at: Optional[datetime] = None
    location: Optional[str] = None
    remark: Optional[str] = None
    expected_delivery: Optional[str] = None
    courier_name: Optional[str] = None
    awb: Optional[str] = None
    rate: Optional[float] = None
    payment: str
    cod_amount: float = 0
    needs_pickup_request: bool = Field(False, description="Booked, but the courier has not been asked to collect yet")
    pickup_scheduled_date: Optional[str] = None
    has_label: bool = False
    # What this booking's courier can do now (no partner named: just yes or no).
    has_manifest: bool = False
    can_change_address: bool = False
    can_mark_paid: bool = False
    can_retry_delivery: bool = False
    message: Optional[str] = None
    created_at: datetime
    booked_at: Optional[datetime] = None


class StaffShipmentView(ShipmentView):
    provider: str
    courier_id: str
    provider_order_id: Optional[str] = None
    shipment_id: Optional[str] = None
    partner_tracking_url: Optional[str] = None
    label_url: Optional[str] = None
    pickup_requested: Optional[bool] = None
    problem: Optional[str] = None
    boutique_name: Optional[str] = None


class FailedDeliveryIn(BaseModel):
    """What to do after the courier could not deliver."""

    action: Literal["reattempt", "return"] = Field(..., description="reattempt = try again; return = send it back to the boutique")
    reattempt_date: Optional[date] = Field(None, description="Needed to try again: today or later")
    remark: Optional[str] = Field(None, max_length=200, description="Needed to send it back: why")
    phone: Optional[str] = Field(None, pattern=r"^\d{10}$", description="The customer's number for the new attempt")
    address: Optional[str] = Field(None, max_length=200, description="A corrected address for the new attempt")

    @model_validator(mode="after")
    def _needs(self):
        if self.action == "reattempt" and not self.reattempt_date:
            raise ValueError("Choose the day for the new delivery attempt")
        if self.action == "reattempt" and self.reattempt_date and self.reattempt_date < date.today():
            raise ValueError("The new delivery attempt cannot be in the past")
        if self.action == "return" and not (self.remark or "").strip():
            raise ValueError("Say why the parcel goes back")
        return self


class RemittanceBoutique(BaseModel):
    boutique_id: str
    boutique_name: Optional[str] = None
    parcels: int
    amount: float = Field(..., description="COD the partner paid out for this boutique's parcels")
    expected: float = Field(..., description="COD this boutique's parcels were booked to collect")


class RemittanceReport(BaseModel):
    """One day's COD payout from a partner, matched to boutiques by AWB (staff)."""

    date: date
    partner: str
    remittances: List[dict] = Field(..., description="The partner's own payout lines")
    total_amount: float
    boutiques: List[RemittanceBoutique]
    unmatched: List[dict] = Field(..., description="Paid parcels with no booking here")


class ShipmentIds(BaseModel):
    ids: Optional[List[int]] = Field(None, max_length=500, description="Empty = every one still moving")


class StaffShipmentList(BaseModel):
    total: int
    shipments: List[StaffShipmentView]
