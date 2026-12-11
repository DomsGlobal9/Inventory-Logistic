"""Shapes for shops' stores. StoreView is for the shop and names no courier partner; StaffStore has everything."""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

# Wide on purpose: what is wrong is said in words a shop can act on (400), not as a list of fields (422).
Text = Field("", max_length=1000)


class StoreIn(BaseModel):
    """A store as Inventory has it."""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Text
    contact_name: str = Text
    phone: str = Field("", max_length=30, examples=["9876543210"])
    email: str = Text
    address: str = Field("", max_length=1000, description="Without the PIN code; at most 160 characters")
    pincode: str = Field("", max_length=20, examples=["500034"])


class StoreView(BaseModel):
    location_id: str
    name: Optional[str] = None
    status: Literal["READY", "IN_PROGRESS", "ACTION_NEEDED"] = Field(..., description="READY: parcels can be booked from it")
    message: Optional[str] = Field(None, description="For the shop, in plain words")
    changing: bool = Field(False, description="A new address is on its way; couriers still collect from the old one")


class StoreClosed(BaseModel):
    location_id: str
    closed: bool = True


class StaffStore(BaseModel):
    id: int
    client_id: str
    shop_name: Optional[str] = None
    location_id: str
    name: Optional[str] = None
    contact_name: str
    phone: str
    email: str
    address: str
    address_2: Optional[str] = None
    city: str
    state: str
    pincode: str
    status: str
    by_hand: bool
    todo: Optional[str] = Field(None, description="What a person has to do. Empty: nothing")
    problem: Optional[str] = None
    ask_shop: Optional[str] = None
    can_retry: bool
    phone_unverified: bool
    partners: Dict[str, Any]
    created_at: datetime


class StaffStoreList(BaseModel):
    registration_on: bool = Field(..., description="Addresses are registered by themselves on this server (STORE_REGISTRATION)")
    stores: List[StaffStore]


class By(BaseModel):
    by: str = Field(..., min_length=1, max_length=200)


class Retry(By):
    ithink_state_id: Optional[int] = Field(None, ge=1, description="Only when iThink's state could not be matched by name")
    ithink_city_id: Optional[int] = Field(None, ge=1)


class AskShop(By):
    reason: str = Field(..., min_length=3, max_length=500, description="The shop reads this")
