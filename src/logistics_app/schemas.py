from datetime import date
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from src.config.order_config import MAX_ITEM_PRICE


class QuoteQuery(BaseModel):
    """Provider-neutral quote request."""

    pickup_postcode: str = Field(..., pattern=r"^\d{6}$", description="Boutique PIN code", examples=["500001"])
    delivery_postcode: str = Field(..., pattern=r"^\d{6}$", description="Customer PIN code", examples=["560038"])
    weight: float = Field(..., gt=0, description="kg", examples=[0.5])
    cod: bool = Field(False, description="true = Cash on Delivery")
    length: Optional[float] = Field(None, gt=0, description="cm")
    breadth: Optional[float] = Field(None, gt=0, description="cm")
    height: Optional[float] = Field(None, gt=0, description="cm")
    declared_value: Optional[float] = Field(None, ge=0, description="Order value in ₹")
    mode: Optional[Literal["Surface", "Air"]] = None


class Quote(BaseModel):
    """One courier option from one provider, in the same shape for every provider."""

    provider: str = Field(..., description="e.g. 'shiprocket'")
    courier_id: str = Field(..., description="Provider's courier ID (needed later to book)")
    courier_name: str
    rate: Optional[float] = Field(None, description="Total charge in ₹")
    freight_charge: Optional[float] = None
    cod_charges: Optional[float] = None
    rto_charges: Optional[float] = Field(None, description="₹ if it comes back undelivered, when the provider says")
    estimated_delivery_days: Optional[int] = None
    etd: Optional[str] = Field(None, description="Estimated delivery date as the provider gives it")
    mode: Optional[str] = None
    cod_available: Optional[bool] = None
    rating: Optional[float] = None
    recommended: bool = Field(False, description="The provider's own recommendation")


class ProviderResult(BaseModel):
    provider: str
    status: Literal["ok", "timeout", "error"]
    quotes: int = Field(0, description="Number of options this provider returned")
    duration_ms: int
    message: Optional[str] = None


class QuoteResponse(BaseModel):
    serviceable: bool
    pickup_postcode: str
    delivery_postcode: str
    total_quotes: int
    cheapest: Optional[Quote] = None
    fastest: Optional[Quote] = None
    quotes: List[Quote] = Field(..., description="All options from all providers, cheapest first")
    providers: List[ProviderResult] = Field(..., description="How each provider answered")


# ---------- Booking ----------


class ShipmentAddress(BaseModel):
    name: str = Field(..., min_length=1, examples=["Ananya Rao"])
    phone: str = Field(..., pattern=r"^\d{10}$", examples=["9876543210"])
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", description="Both partners need a real-looking email", examples=["ananya.rao@gmail.com"])
    address: str = Field(..., min_length=3, examples=["Flat 402, Lake View Apartments"])
    address_2: Optional[str] = Field(None, examples=["Near Indiranagar Metro"])
    city: str = Field(..., min_length=1, max_length=30, examples=["Bengaluru"])
    state: str = Field(..., min_length=1, examples=["Karnataka"])
    pincode: str = Field(..., pattern=r"^\d{6}$", examples=["560038"])
    country: str = "India"


class ShipmentItem(BaseModel):
    name: str = Field(..., min_length=1, examples=["Silk Saree - Maroon"])
    sku: Optional[str] = Field(None, max_length=50)
    quantity: int = Field(..., ge=1, examples=[1])
    price: float = Field(..., ge=0, le=MAX_ITEM_PRICE, description=f"Per unit (₹), at most ₹{MAX_ITEM_PRICE:g}", examples=[1])
    hsn_code: str = Field(..., min_length=2, max_length=10, description="Needed by iThink", examples=["5007"])


class ShipmentPickup(BaseModel):
    """The boutique's pickup address as each partner knows it."""

    postcode: str = Field(..., pattern=r"^\d{6}$", examples=["500001"])
    shiprocket_location: Optional[str] = Field(None, description="Shiprocket pickup location name (needed to book with Shiprocket)", examples=["Primary"])
    ithink_warehouse_id: Optional[int] = Field(None, ge=1, description="iThink warehouse ID (needed to book with iThink)", examples=[94])


class BookShipmentRequest(BaseModel):
    """An order plus the courier chosen from GET /logistics/quotes. Booking is charged by that partner."""

    provider: str = Field(..., description="`provider` of the chosen quote", examples=["ithink"])
    courier_id: str = Field(..., min_length=1, description="`courier_id` of the chosen quote", examples=["delhivery:surface"])
    order_number: str = Field(..., min_length=1, max_length=50, examples=["SCZ-1001"])
    order_date: date = Field(default_factory=date.today)
    pickup: ShipmentPickup
    customer: ShipmentAddress
    items: List[ShipmentItem] = Field(..., min_length=1, max_length=40)
    payment: Literal["prepaid", "cod"] = "prepaid"
    weight: float = Field(..., gt=0, description="kg", examples=[0.5])
    length: float = Field(..., gt=0.5, description="cm", examples=[30])
    breadth: float = Field(..., gt=0.5, description="cm", examples=[25])
    height: float = Field(..., gt=0.5, description="cm", examples=[5])
    shipping_charges: float = Field(0, ge=0, description="What the customer paid for delivery")
    discount: float = Field(0, ge=0)
    reseller_name: Optional[str] = Field(None, description="Sender name on the label")

    @model_validator(mode="after")
    def _pickup_known_to_partner(self):
        if self.provider == "shiprocket" and not self.pickup.shiprocket_location:
            raise ValueError("Pick a Shiprocket pickup location (pickup.shiprocket_location) to book with Shiprocket")
        if self.provider == "ithink" and not self.pickup.ithink_warehouse_id:
            raise ValueError("Pick an iThink warehouse (pickup.ithink_warehouse_id) to book with iThink")
        return self

    @property
    def total(self) -> float:
        items_total = sum(i.quantity * i.price for i in self.items)
        return round(max(items_total + self.shipping_charges - self.discount, 0), 2)


class BookShipmentResponse(BaseModel):
    booked: bool = Field(..., description="True when the partner assigned a courier and AWB")
    provider: str
    order_number: str
    courier_id: str
    courier_name: Optional[str] = None
    awb: Optional[str] = None
    provider_order_id: Optional[str] = Field(None, description="The partner's own order ID")
    shipment_id: Optional[str] = None
    tracking_url: Optional[str] = None
    pickup_scheduled_date: Optional[str] = None
    label_url: Optional[str] = Field(None, description="Label PDF (https), fetched right after booking")
    pickup_requested: Optional[bool] = Field(
        None, description="Shiprocket: whether the courier was asked to collect the parcel (false = ask again with "
        "POST /shiprocket/courier/pickup). Empty for iThink, whose booking includes the pickup")
    follow_up_problem: Optional[str] = Field(
        None, description="Booked, but the pickup request or the label failed; the booking itself stands")
    message: str
