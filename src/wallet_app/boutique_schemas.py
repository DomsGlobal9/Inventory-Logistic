"""Shapes of a boutique's wallet and of online recharges, as the CRM and the admin screen use them.
Amounts are rupees (two decimals) here; the database keeps paise."""
from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

PAYMENT_ID = r"^pay_[A-Za-z0-9]{6,30}$"
ORDER_ID = r"^order_[A-Za-z0-9]{6,30}$"


class RechargeState(BaseModel):
    recharge_enabled: bool = Field(..., description="Online recharges can be made on this server now")
    recharge_mode: Optional[str] = Field(None, description="test: Razorpay test mode, no real money")
    recharge_message: Optional[str] = Field(None, description="Why online recharges are off, when they are")


class BoutiqueWalletView(RechargeState):
    boutique_id: str
    enabled: bool = Field(..., description="Bookings are paid from this wallet. Off = bookings are not charged")
    available: float = Field(..., description="The balance less what is held (₹)")
    held: float = Field(..., description="Set aside for bookings whose result is not known yet (₹)")
    currency: str = "INR"
    extra_limit: float = Field(0, description="How far below zero a booking may go (₹)")
    can_spend: float = Field(0, description="available + extra_limit: what a booking may cost now (₹)")
    min_recharge: float = Field(0, description="The smallest recharge (₹)")


class StaffWalletView(BoutiqueWalletView):
    boutique_name: str
    has_wallet: bool
    enabled_by: Optional[str] = None
    enabled_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class StaffWalletList(RechargeState):
    total: int
    wallets: List[StaffWalletView]


class TransactionView(BaseModel):
    id: int
    kind: Literal["RECHARGE", "HOLD", "CAPTURE", "RELEASE", "REFUND", "ADJUSTMENT"]
    amount: float
    available_change: float
    held_change: float
    available_after: float
    held_after: float
    shipment_id: Optional[int] = None
    order_number: Optional[str] = None
    recharge_id: Optional[int] = None
    note: Optional[str] = None
    by: Optional[str] = None
    created_at: datetime


class RechargeView(BaseModel):
    id: int
    boutique_id: Optional[str] = None
    client_id: Optional[str] = Field(None, description="For a shop of Inventory instead of a boutique")
    amount: float = Field(..., description="What was paid (₹)")
    fee: Optional[float] = Field(None, description="Razorpay's fee, GST included (₹)")
    tax: Optional[float] = Field(None, description="The GST part of the fee (₹)")
    credited: Optional[float] = Field(None, description="What went into the wallet (₹)")
    taken_back: float = Field(0, description="Refunded at Razorpay, or lost in a dispute (₹)")
    currency: str
    mode: str
    status: Literal["CREATED", "PAID", "FAILED"]
    razorpay_order_id: Optional[str] = None
    razorpay_payment_id: Optional[str] = None
    credited_via: Optional[str] = None
    message: Optional[str] = None
    created_at: datetime
    paid_at: Optional[datetime] = None


class CheckoutOptions(BaseModel):
    """What Razorpay Checkout (checkout.js) is opened with. amount is in paise, as Checkout wants it."""

    key_id: str
    order_id: str
    amount: int
    currency: str
    name: str
    description: str
    receipt: str
    mode: str


class RechargeStart(BaseModel):
    recharge: RechargeView
    checkout: CheckoutOptions


def _two_places(value: Decimal) -> Decimal:
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("can have at most two decimal places (paise)")
    return value


class RechargeIn(BaseModel):
    amount: Decimal = Field(..., gt=0, le=500000, description="₹, at least the smallest recharge", examples=["500"])
    by: Optional[str] = Field(None, max_length=200, description="Who started it (for the record)")

    _places = field_validator("amount")(_two_places)


class VerifyIn(BaseModel):
    """What Checkout's handler receives after a successful payment."""

    razorpay_order_id: str = Field(..., pattern=ORDER_ID)
    razorpay_payment_id: str = Field(..., pattern=PAYMENT_ID)
    razorpay_signature: str = Field(..., pattern=r"^[0-9a-f]{64}$")


class EnabledIn(BaseModel):
    enabled: bool
    by: str = Field(..., min_length=1, max_length=200)


class AdjustmentIn(BaseModel):
    amount: Decimal = Field(..., ge=-100000000, le=100000000, description="₹: positive adds money, negative takes it (may go below zero)")
    reason: str = Field(..., min_length=3, max_length=500)
    by: str = Field(..., min_length=1, max_length=200)

    @field_validator("amount")
    @classmethod
    def _not_zero(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("cannot be zero")
        return _two_places(value)


class CheckProblem(BaseModel):
    boutique_id: str
    what: str
    expected: float
    actual: float


class CheckReport(BaseModel):
    ok: bool
    wallets: int
    problems: List[CheckProblem]


class WebhookAnswer(BaseModel):
    handled: bool
