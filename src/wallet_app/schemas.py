"""Shapes for the shipping wallet. Every amount is whole paise and its name ends in `_paise`."""
from datetime import date, datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

MAX_PAISE = 100_000_000_00  # ₹10 crore: a typing mistake, not a payment
Paise = Field(..., gt=0, le=MAX_PAISE)
Name = Field(..., min_length=1, max_length=200, description="Who did this (it is written in the book)")
Reason = Field(..., min_length=3, max_length=500)
RequestId = Field(..., min_length=8, max_length=80, description="Your own number for this action: the same one sent twice does it once")


# ---------- Shops and boutiques ----------

class WalletView(BaseModel):
    wallet_id: int
    name: Optional[str] = None
    in_use: bool = Field(..., description="Parcels are paid from this wallet. False = shipping works as before")
    balance_paise: int
    held_paise: int = Field(..., description="Set aside for parcels being booked or waiting")
    extra_limit_paise: int
    can_spend_paise: int = Field(..., description="balance - held + extra limit")
    low: bool
    low_line_paise: int
    min_recharge_paise: int
    recharge_enabled: Optional[bool] = Field(None, description="It can be recharged online now")
    recharge_mode: Optional[str] = Field(None, description="test: Razorpay test mode, no real money")
    recharge_message: Optional[str] = Field(None, description="Why online recharges are off, when they are")


class EntryView(BaseModel):
    id: int
    kind: str
    text: str = Field(..., description="What to show on the statement")
    amount_paise: int = Field(..., description="Change of the balance")
    held_paise: int = Field(..., description="Change of the money set aside")
    balance_after: int
    held_after: int
    ref_kind: Optional[str] = None
    ref_id: Optional[str] = Field(None, description="The parcel (parcel_id) or the boutique's shipment (order number)")
    ref_name: Optional[str] = Field(None, description="The number people know it by: the dispatch number, or the order number")
    utr: Optional[str] = None
    reason: Optional[str] = None
    created_at: datetime


class Statement(BaseModel):
    entries: List[EntryView] = Field(..., description="Newest first")
    next_before: Optional[int] = Field(None, description="Pass as `before` for the next page")


class RechargeRequest(BaseModel):
    amount_paise: int = Paise
    utr: str = Field(..., min_length=6, max_length=60, description="The payment's reference number")
    method: Literal["UPI", "BANK"] = "UPI"
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class RechargeView(BaseModel):
    id: int
    wallet_id: int
    amount_paise: int
    utr: str
    method: str
    state: str = Field(..., description="PENDING, CONFIRMED, REJECTED or REVERSED")
    note: Optional[str] = None
    requested_by: str
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    created_at: datetime


class WeightView(BaseModel):
    id: int
    ref_kind: str
    ref_id: str
    ref_name: Optional[str] = Field(None, description="The number people know it by")
    amount_paise: int
    packed_kg: Optional[str] = None
    charged_kg: Optional[str] = None
    proof_url: Optional[str] = None
    state: str
    dispute_until: datetime
    dispute_note: Optional[str] = None
    created_at: datetime
    decided_at: Optional[datetime] = None


class DisputeRequest(BaseModel):
    note: str = Reason


# ---------- A shop's parcels ----------

class PriceRequest(BaseModel):
    """The packed box, before it is closed."""

    location_id: str = Field(..., min_length=1, max_length=100, description="Inventory's store ID (pickup.location_id)")
    delivery_postcode: str = Field(..., pattern=r"^\d{6}$")
    weight: float = Field(..., gt=0, description="kg")
    length: float = Field(..., gt=0, description="cm")
    breadth: float = Field(..., gt=0)
    height: float = Field(..., gt=0)
    cod: bool = False
    declared_value: Optional[float] = Field(None, ge=0, description="Order value in ₹")


class PriceView(BaseModel):
    price_id: str = Field(..., description="Send it in parcel.ready as `shipping_price_id` (30 minutes): this price is then the one charged")
    price_paise: int = Field(..., description="Everything included")
    return_price_paise: int = Field(..., description="Charged only if the parcel comes back undelivered")
    courier_name: str
    estimated_delivery_days: Optional[int] = None
    wallet_in_use: bool
    can_spend_paise: int
    enough: bool
    short_by_paise: int


class CourierPrice(BaseModel):
    price_id: str = Field(..., description="Send it to POST .../book: that courier, at this price")
    courier_name: str
    price_paise: int = Field(..., description="Everything included")
    return_price_paise: int = Field(..., description="Charged only if the parcel comes back undelivered")
    estimated_delivery_days: Optional[int] = None
    cheapest: bool
    fastest: bool
    enough: bool = Field(..., description="The wallet can pay it now")
    short_by_paise: int


class ParcelPrices(BaseModel):
    options: List[CourierPrice] = Field(..., description="Cheapest first")
    partial: bool = Field(..., description="Some couriers did not answer: asking again may show more")
    wallet_in_use: bool
    can_spend_paise: int
    valid_until: datetime


class BookRequest(BaseModel):
    price_id: str = Field(..., min_length=1, max_length=40)
    by: str = Name


class ParcelCan(BaseModel):
    can_book: bool = Field(..., description="Show the prices (GET .../prices) and Book")
    can_cancel: bool
    can_book_again: bool
    must_accept_price: bool
    has_label: bool
    has_manifest: bool
    can_request_pickup: bool
    can_change_address: bool
    can_mark_paid: bool
    can_retry_delivery: bool


class TimelineLine(BaseModel):
    status: str
    at: datetime
    note: Optional[str] = None


class ShopParcel(BaseModel):
    """A parcel as its shop may see it: no partner, no cost of ours."""

    parcel_id: str
    order_number: Optional[str] = None
    dispatch_number: Optional[str] = None
    state: str
    status: Optional[str] = None
    status_at: Optional[datetime] = None
    message: Optional[str] = Field(None, description="What is wrong or awaited, in plain words")
    courier_name: Optional[str] = None
    awb: Optional[str] = None
    tracking_url: Optional[str] = Field(None, description="Empty when the link names a courier partner: show the timeline instead")
    price_paise: Optional[int] = None
    return_price_paise: Optional[int] = None
    paid: bool = False
    refunded_paise: int = 0
    cod_paise: int = Field(0, description="Cash the courier still has to collect")
    waiting_since: Optional[datetime] = None
    remind_owner: bool = Field(False, description="Waiting for money for 3 days or more")
    received_at: Optional[datetime] = None
    booked_at: Optional[datetime] = None
    can: ParcelCan
    timeline: Optional[List[TimelineLine]] = None


class ShopParcelList(BaseModel):
    total: int
    parcels: List[ShopParcel]


class ByRequest(BaseModel):
    by: str = Name


class FailedDeliveryRequest(BaseModel):
    action: Literal["reattempt", "return"]
    reattempt_date: Optional[date] = None
    remark: Optional[str] = Field(None, max_length=200, description="Needed to send it back: why")
    phone: Optional[str] = Field(None, pattern=r"^\d{10}$")
    address: Optional[str] = Field(None, max_length=200)
    by: str = Name

    @model_validator(mode="after")
    def _needs(self):
        if self.action == "reattempt" and (not self.reattempt_date or self.reattempt_date < date.today()):
            raise ValueError("Choose the day for the new delivery attempt, today or later")
        if self.action == "return" and not (self.remark or "").strip():
            raise ValueError("Say why the parcel goes back")
        return self


# ---------- Staff ----------

class StaffRecharge(BaseModel):
    amount_paise: int = Paise
    utr: str = Field(..., min_length=6, max_length=60)
    method: Literal["UPI", "BANK", "ONLINE"] = "BANK"
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class ConfirmRecharge(BaseModel):
    by: str = Name
    amount_paise: Optional[int] = Field(None, gt=0, le=MAX_PAISE, description="What really arrived, when it differs")


class Because(BaseModel):
    by: str = Name
    reason: str = Reason


class Correction(Because):
    amount_paise: int = Field(..., ge=-MAX_PAISE, le=MAX_PAISE, description="+ adds, - takes back")
    request_id: str = RequestId

    @model_validator(mode="after")
    def _not_zero(self):
        if not self.amount_paise:
            raise ValueError("A correction cannot be ₹0")
        return self


class MoveMoney(Because):
    to_wallet_id: int
    amount_paise: int = Paise
    request_id: str = RequestId


class Settle(Because):
    request_id: str = RequestId


class WalletChange(BaseModel):
    """Only what is sent is changed; null puts a limit back to the usual one."""

    name: Optional[str] = Field(None, max_length=200)
    enforced: Optional[bool] = Field(None, description="true / false for this wallet only; null = follow the setting")
    extra_limit_paise: Optional[int] = Field(None, ge=0, le=MAX_PAISE)
    low_balance_paise: Optional[int] = Field(None, ge=0, le=MAX_PAISE)
    cod_set_off_agreed: Optional[bool] = Field(None, description="The shop agreed that its debt is taken from its COD money")
    by: str = Name


class OwnerRef(BaseModel):
    kind: Literal["shop", "boutique"]
    owner_id: str = Field(..., min_length=1, max_length=100)


class SettingsChange(BaseModel):
    enabled: Optional[bool] = Field(None, description="Every shop and boutique pays from its wallet")
    margin_paise: Optional[int] = Field(None, ge=0, le=100000)
    gst_percent: Optional[float] = Field(None, ge=0, le=40)
    ithink_rate_includes_gst: Optional[bool] = None
    shiprocket_rate_includes_gst: Optional[bool] = None
    auto_extra_limit_paise: Optional[int] = Field(None, ge=0, le=MAX_PAISE)
    absorb_cap_paise: Optional[int] = Field(None, ge=0, le=100000)
    min_recharge_paise: Optional[int] = Field(None, ge=100, le=MAX_PAISE)
    razorpay_fee_paid_by: Optional[Literal["shop", "scaleezy"]] = Field(None, description="Who pays Razorpay's fee on online recharges")
    low_wallet_paise: Optional[int] = Field(None, ge=0, le=MAX_PAISE)
    return_percent: Optional[float] = Field(None, ge=0, le=300)
    cod_enabled: Optional[bool] = None
    store_registration: Optional[bool] = Field(None, description="Register pickup addresses with the couriers by themselves")
    cod_limit_paise: Optional[int] = Field(None, ge=100, le=MAX_PAISE, description="null = no limit")
    by: str = Name

    @model_validator(mode="after")
    def _only_the_limit_may_be_empty(self):
        empty = [k for k in self.model_fields_set if k not in ("by", "cod_limit_paise") and getattr(self, k) is None]
        if empty:
            raise ValueError(f"{', '.join(sorted(empty))} cannot be empty")
        return self


class MarginRule(BaseModel):
    margin_paise: int = Field(..., ge=0, le=100000)
    wallet_id: Optional[int] = Field(None, description="Empty = everyone")
    starts_at: Optional[datetime] = Field(None, description="Empty = now. A price already held never changes")
    by: str = Name


class RefundRequest(Because):
    amount_paise: int = Paise
    request_id: str = RequestId


class WeightCharge(BaseModel):
    cost_paise: int = Field(..., gt=0, le=10_000_00, description="The extra the partner billed us, as it stands on its bill (GST is added only where its rates have none)")
    charged_kg: str = Field(..., max_length=20)
    packed_kg: Optional[str] = Field(None, max_length=20)
    proof_url: str = Field(..., pattern=r"^https://", max_length=1000, description="The courier's photo or weight slip")
    by: str = Name


class DecideWeight(BaseModel):
    won: bool
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class ClaimPaid(BaseModel):
    amount_paise: int = Paise
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class DecideBooking(BaseModel):
    """Staff looked in the partner's panel: is it booked or not?"""

    booked: bool
    awb: Optional[str] = Field(None, max_length=60)
    courier_name: Optional[str] = Field(None, max_length=120)
    provider_order_id: Optional[str] = Field(None, max_length=60)
    shipment_id: Optional[str] = Field(None, max_length=60)
    by: str = Name

    @model_validator(mode="after")
    def _awb(self):
        if self.booked and not (self.awb or "").strip():
            raise ValueError("Give the tracking number (AWB) from the partner's panel")
        return self


class BalanceIn(BaseModel):
    balance_paise: int = Field(..., ge=-MAX_PAISE, le=MAX_PAISE)
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class OurRecharge(BaseModel):
    amount_paise: int = Paise
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class Payout(BaseModel):
    amount_paise: int = Field(..., ge=0, le=MAX_PAISE, description="Sent to the shop's bank")
    set_off_paise: int = Field(0, ge=0, le=MAX_PAISE, description="Used to clear the shop's own wallet debt (needs its agreement)")
    bank_ref: str = Field(..., min_length=6, max_length=60)
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)


class CloseIssue(BaseModel):
    by: str = Name
    note: Optional[str] = Field(None, max_length=500)

