"""Shapes for boutiques and their pickups.

Two views of a pickup on purpose: PickupView (for the boutique, through the CRM) has no partner
in it at all; StaffPickupView (Scaleezy staff) has everything. The CRM must only ever pass the
first to a boutique.
"""
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

PENDING_APPROVAL = "PENDING_APPROVAL"
REJECTED = "REJECTED"
VERIFYING = "VERIFYING"
READY = "READY"
RETIRED = "RETIRED"
PickupStatus = Literal["PENDING_APPROVAL", "REJECTED", "VERIFYING", "READY", "RETIRED"]

# Where the courier goes and whom it calls: changing one of these on a registered pickup needs
# Scaleezy's approval and a new registration with the partners (they cannot edit a pickup).
LOCATION_FIELDS = ("phone", "address", "address_2", "city", "state", "pincode")
ADDRESS_FIELDS = ("label", "contact_name", "phone", "email", "address", "address_2", "city", "state", "pincode")

PHONE = r"^\d{10}$"
PINCODE = r"^\d{6}$"
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Typed(BaseModel):
    """Text people type: spaces around it are dropped before any length check."""

    model_config = ConfigDict(str_strip_whitespace=True)


class BoutiqueIn(Typed):
    name: str = Field(..., min_length=1, max_length=200, examples=["Lakshmi Boutique"])


class Boutique(BaseModel):
    boutique_id: str
    name: str
    created_at: datetime
    updated_at: datetime


class PickupIn(Typed):
    """A pickup address as the boutique gives it. Phone and PIN code as digits only."""

    label: Optional[str] = Field(None, max_length=100, examples=["Main store"])
    contact_name: str = Field(..., min_length=1, max_length=100, examples=["Jyoti"])
    phone: str = Field(..., pattern=PHONE, examples=["9876543210"])
    email: str = Field(..., max_length=254, pattern=EMAIL, examples=["studio@example.com"])
    address: str = Field(..., min_length=3, max_length=80, examples=["Shop 12, Road No 3, Banjara Hills"])
    address_2: Optional[str] = Field(None, max_length=80)
    city: str = Field(..., min_length=1, max_length=30, examples=["Hyderabad"])
    state: str = Field(..., min_length=1, max_length=50, examples=["Telangana"])
    pincode: str = Field(..., pattern=PINCODE, examples=["500034"])


class PickupEdit(Typed):
    """Only the fields that change."""

    label: Optional[str] = Field(None, max_length=100)
    contact_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, pattern=PHONE)
    email: Optional[str] = Field(None, max_length=254, pattern=EMAIL)
    address: Optional[str] = Field(None, min_length=3, max_length=80)
    address_2: Optional[str] = Field(None, max_length=80)
    city: Optional[str] = Field(None, min_length=1, max_length=30)
    state: Optional[str] = Field(None, min_length=1, max_length=50)
    pincode: Optional[str] = Field(None, pattern=PINCODE)


class PickupView(BaseModel):
    """What a boutique may see: its address and where it stands. No partner names or IDs."""

    id: int
    boutique_id: str
    label: Optional[str] = None
    contact_name: str
    phone: str
    email: str
    address: str
    address_2: Optional[str] = None
    city: str
    state: str
    pincode: str
    status: PickupStatus
    is_default: bool
    replaces_id: Optional[int] = Field(None, description="The pickup this new version replaces once it is READY")
    reject_reason: Optional[str] = None
    created_at: datetime
    ready_at: Optional[datetime] = None


class PartnerState(BaseModel):
    ready: bool
    reference: Optional[str] = Field(None, description="Shiprocket pickup name / iThink warehouse ID")
    detail: Optional[str] = Field(None, description="e.g. phone not verified, waiting for iThink's approval")


class StaffPickupView(PickupView):
    """Everything, for Scaleezy staff."""

    boutique_name: Optional[str] = None
    problem: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    shiprocket_location: Optional[str] = None
    shiprocket_phone_verified: bool = False
    ithink_warehouse_id: Optional[int] = None
    ithink_status: Optional[str] = None
    ithink_checked_at: Optional[datetime] = None
    tries: Optional[int] = None
    retry_at: Optional[datetime] = Field(None, description="A partner could not be reached: asked again by itself then")
    retired_at: Optional[datetime] = None
    partners: dict = Field(default_factory=dict, description="{partner: PartnerState}")


class StaffPickupList(BaseModel):
    total: int
    pickups: List[StaffPickupView]


class ApproveIn(Typed):
    by: str = Field(..., min_length=1, max_length=200, description="Who approved it (staff email)")
    ithink_state_id: Optional[int] = Field(None, ge=1, description="Only when iThink's state could not be matched by name")
    ithink_city_id: Optional[int] = Field(None, ge=1, description="Only when iThink's city could not be matched by name")


class RejectIn(Typed):
    by: str = Field(..., min_length=1, max_length=200)
    reason: str = Field(..., min_length=3, max_length=500, description="Shown to the boutique")


class RetryIn(BaseModel):
    ithink_state_id: Optional[int] = Field(None, ge=1)
    ithink_city_id: Optional[int] = Field(None, ge=1)


class ImportIn(PickupIn):
    """A pickup registered with the partners before this service kept the record (one-off move
    from the CRM). Nothing is sent to the partners: their IDs are taken as given."""

    boutique_name: str = Field(..., min_length=1, max_length=200)
    is_default: bool = False
    shiprocket_location: Optional[str] = Field(None, max_length=36)
    shiprocket_phone_verified: bool = False
    ithink_warehouse_id: Optional[int] = Field(None, ge=1)
    ithink_status: Optional[Literal["pending", "approved"]] = None
    by: str = Field(..., min_length=1, max_length=200)


class BookingPickup(BaseModel):
    """What booking from this pickup needs (server to server; never shown to a boutique)."""

    pickup_id: int
    postcode: str
    shiprocket_location: Optional[str] = None
    ithink_warehouse_id: Optional[int] = None
