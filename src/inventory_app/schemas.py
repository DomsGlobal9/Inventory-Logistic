from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

# The statuses Inventory accepts on POST /shops/{clientId}/parcels/{parcel_id}/updates.
ParcelStatus = Literal[
    "BOOKED", "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "FAILED_ATTEMPT",
    "RTO_INITIATED", "RTO_DELIVERED", "CANCELLED", "LOST",
]
# After these, nothing more happens to a parcel: we stop asking the partner where it is.
FINAL_STATUSES = {"DELIVERED", "RTO_DELIVERED", "CANCELLED", "LOST"}

ParcelState = Literal["READY", "BOOKING", "BOOKED", "NEEDS_ATTENTION", "UNKNOWN", "WAITING_FOR_MONEY",
                      "WAITING_FOR_SCALEEZY", "WAITING_FOR_COURIER", "CANCELLED"]


# ---------- Events from Inventory (POST /inventory/events) ----------
# Lenient on purpose: an event we can't fully read is still stored (and answered 2xx), because a
# refusal makes Inventory retry the whole batch 12 times. Parcel payloads are checked when booked.

class InventoryEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(..., min_length=1, max_length=100)
    sequence: Optional[str] = None
    kind: str = Field(..., min_length=1, max_length=60)
    occurredAt: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("sequence", mode="before")
    @classmethod
    def _sequence_as_text(cls, value: Any) -> Optional[str]:
        return None if value is None else str(value)


class InventoryEventBatch(BaseModel):
    model_config = ConfigDict(extra="allow")

    module: Optional[str] = None
    clientId: str = Field(..., min_length=1, max_length=100)
    source: Optional[str] = None
    events: List[InventoryEvent] = Field(default_factory=list)


class EventsAccepted(BaseModel):
    success: bool = True
    data: Dict[str, Any]


# ---------- The parcel.ready payload ----------

class ParcelPickup(BaseModel):
    model_config = ConfigDict(extra="allow")
    location_id: str
    name: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None


class ParcelCustomerAddress(BaseModel):
    model_config = ConfigDict(extra="allow")
    text: str = ""
    pincode: Optional[str] = None


class ParcelCustomer(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str = ""
    phone: Optional[str] = None
    email: Optional[str] = None
    address: ParcelCustomerAddress = Field(default_factory=ParcelCustomerAddress)


class ParcelPayment(BaseModel):
    model_config = ConfigDict(extra="allow")
    method: str = "PREPAID"
    cod_amount: float = 0


class ParcelItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    sku: Optional[str] = None
    name: str
    units: int = Field(..., ge=1)
    selling_price: float = Field(..., ge=0)
    discount: float = 0
    tax_rate: Optional[float] = None
    hsn_code: Optional[str] = None


class ParcelPackage(BaseModel):
    model_config = ConfigDict(extra="allow")
    box: Optional[str] = None
    length_cm: float = Field(..., gt=0)
    breadth_cm: float = Field(..., gt=0)
    height_cm: float = Field(..., gt=0)
    weight_kg: float = Field(..., gt=0)


class ParcelReady(BaseModel):
    model_config = ConfigDict(extra="allow")
    parcel_id: str = Field(..., min_length=1, max_length=100)
    order_number: Optional[str] = None
    dispatch_number: Optional[str] = None
    order_date: Optional[str] = None
    channel: Optional[str] = None
    pickup: ParcelPickup
    customer: ParcelCustomer
    payment: ParcelPayment = Field(default_factory=ParcelPayment)
    items: List[ParcelItem] = Field(..., min_length=1)
    sub_total: Optional[float] = None
    package: ParcelPackage
    shipping_price_id: Optional[str] = Field(None, description="`price_id` of the price shown at packing (POST .../shipping-price)")
    choose_courier: bool = Field(False, description="true: nothing is booked until the shop picks a price (GET .../prices, POST .../book)")
    packed_by: Optional[str] = None
    packed_at: Optional[str] = None


# ---------- What we send back (POST /shops/{clientId}/parcels/{parcel_id}/updates) ----------

class ParcelUpdate(BaseModel):
    status: ParcelStatus
    courier: Optional[str] = None
    awb: Optional[str] = None
    tracking_url: Optional[str] = Field(None, pattern=r"^https://")
    label_url: Optional[str] = Field(None, pattern=r"^https://")
    at: datetime = Field(..., description="When it really happened (not when we send it)")
    cod_collected: Optional[float] = Field(None, ge=0, description="₹ the courier collected, once we have the money")
    note: Optional[str] = Field(None, max_length=500)


class CashCollectedRequest(BaseModel):
    """Cash on delivery that has reached us, for Inventory's `cod_collected` (their note, section 4)."""

    amount: float = Field(..., gt=0, description="₹ the courier collected and paid over")
    by: Optional[str] = Field(None, max_length=200, description="Who saw the money arrive")


# ---------- Shops, pickups, booking ----------

class ShopSwitchRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=200, description="The shop's name, for people")


class Shop(BaseModel):
    client_id: str
    name: Optional[str] = None
    enabled: bool
    enabled_at: Optional[datetime] = None
    disabled_at: Optional[datetime] = None


class PickupMappingRequest(BaseModel):
    """Which partner pickup address one of the shop's stores ships from."""

    name: Optional[str] = Field(None, max_length=200, description="Inventory's store name, for people", examples=["Main Store"])
    postcode: str = Field(..., pattern=r"^\d{6}$", description="The store's PIN code (used for quotes)", examples=["500001"])
    shiprocket_location: Optional[str] = Field(None, max_length=100, description="Shiprocket pickup location name", examples=["Primary"])
    ithink_warehouse_id: Optional[int] = Field(None, ge=1, description="iThink warehouse ID", examples=[94])


class PickupMapping(PickupMappingRequest):
    client_id: str
    location_id: str
    updated_at: Optional[datetime] = None


class ParcelView(BaseModel):
    parcel_id: str
    client_id: str
    order_number: Optional[str] = None
    dispatch_number: Optional[str] = None
    state: str
    problem: Optional[str] = None
    provider: Optional[str] = None
    courier_name: Optional[str] = None
    awb: Optional[str] = None
    tracking_url: Optional[str] = None
    label_url: Optional[str] = None
    rate: Optional[float] = None
    status: Optional[str] = None
    status_at: Optional[datetime] = None
    received_at: Optional[datetime] = None
    booked_at: Optional[datetime] = None
    pending_updates: int = 0
    failed_updates: int = 0
    shop_message: Optional[str] = Field(None, description="What the shop reads about it")
    waiting_since: Optional[datetime] = None
    price_changed: bool = False
    price_paise: Optional[int] = Field(None, description="What the shop pays (wallet shops)")
    cost_paise: Optional[int] = Field(None, description="The partner's rate it was priced on")
    wallet_state: Optional[str] = Field(None, description="HELD, CHARGED or RELEASED")
    attempts: Optional[List[Dict[str, Any]]] = Field(None, description="Every time a partner was asked to book it")
    payload: Optional[Dict[str, Any]] = None


class ParcelList(BaseModel):
    total: int
    parcels: List[ParcelView]
