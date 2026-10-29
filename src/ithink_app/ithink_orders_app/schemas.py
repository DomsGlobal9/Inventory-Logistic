import re
from datetime import date, datetime, timedelta
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from src.config.order_config import MAX_ITEM_PRICE
from src.ithink_app.ithink_schemas import AWB_PATTERN, AwbResult, DateRange, Product, split_list

# ---------- Create / sync ----------


class OrderAddress(BaseModel):
    name: str = Field(..., min_length=1, examples=["Ananya Rao"])
    company_name: Optional[str] = None
    address: str = Field(..., min_length=3, examples=["Flat 402, Lake View Apartments"])
    address_2: Optional[str] = Field(None, examples=["Near Indiranagar Metro"])
    address_3: Optional[str] = None
    pincode: str = Field(..., pattern=r"^\d{6}$", examples=["560038"])
    city: Optional[str] = Field(None, examples=["Bengaluru"])
    state: Optional[str] = Field(None, examples=["Karnataka"])
    country: str = "India"
    phone: str = Field(..., pattern=r"^\d{10}$", examples=["9876543210"])
    alt_phone: Optional[str] = Field(None, pattern=r"^\d{10}$")
    email: Optional[str] = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", examples=["ananya@example.com"])


class OrderItem(BaseModel):
    name: str = Field(..., min_length=1, examples=["Silk Saree - Maroon"])
    sku: Optional[str] = Field(None, max_length=50, examples=["SILK-SAREE-MAROON"])
    quantity: int = Field(..., ge=1, examples=[1])
    price: float = Field(..., ge=0, le=MAX_ITEM_PRICE, description=f"Price per unit (₹), at most ₹{MAX_ITEM_PRICE:g}", examples=[1])
    tax_rate: Optional[float] = Field(None, ge=0, description="GST %")
    # Required: iThink fails mid-way without it and still saves an order with no items.
    hsn_code: str = Field(..., min_length=2, max_length=10, description="HSN code, e.g. 5007 silk fabric, 6204 / 6211 women's garments", examples=["5007"])
    discount: Optional[float] = Field(None, ge=0)


class SyncOrderRequest(BaseModel):
    """An order for iThink. `POST /ithink/orders/sync` only pushes it to the iThink panel (no courier, no charge)."""

    order_number: str = Field(..., min_length=1, max_length=50, description="Your unique order number", examples=["SCZ-1001"])
    sub_order: Optional[str] = None
    order_date: date = Field(default_factory=date.today)
    total_amount: float = Field(..., gt=0, description="Order total (₹)", examples=[2499])
    customer: OrderAddress
    billing: Optional[OrderAddress] = Field(None, description="Leave empty when billing = delivery address")
    products: List[OrderItem] = Field(..., min_length=1, max_length=40)
    length: float = Field(..., gt=0, description="cm", examples=[30])
    width: float = Field(..., gt=0, description="cm", examples=[25])
    height: float = Field(..., gt=0, description="cm", examples=[5])
    weight: float = Field(..., gt=0, description="kg", examples=[0.5])
    payment_mode: Literal["prepaid", "cod"] = "prepaid"
    cod_amount: Optional[float] = Field(None, ge=0, description="Amount to collect; defaults to total − advance for COD")
    shipping_charges: float = Field(0, ge=0)
    giftwrap_charges: float = Field(0, ge=0)
    transaction_charges: float = Field(0, ge=0)
    total_discount: float = Field(0, ge=0)
    first_attempt_discount: float = Field(0, ge=0)
    cod_charges: float = Field(0, ge=0)
    advance_amount: float = Field(0, ge=0)
    reseller_name: Optional[str] = Field(None, description="Sender name printed on the label")
    eway_bill_number: Optional[str] = None
    gst_number: Optional[str] = None


class CreateOrderRequest(SyncOrderRequest):
    """`POST /ithink/orders` books a courier and an AWB immediately: the freight is charged to the iThink wallet."""

    pickup_address_id: int = Field(..., ge=1, description="Warehouse ID the courier picks up from")
    return_address_id: Optional[int] = Field(None, ge=1, description="Warehouse ID for returns (defaults to the pickup warehouse)")
    courier: Optional[str] = Field(None, description="delhivery, bluedart, xpressbees, ecom, ekart … (empty = iThink chooses)", examples=["delhivery"])
    service_type: Optional[Literal["air", "surface"]] = Field(None, description="For Delhivery / Bluedart")
    order_type: Literal["forward", "reverse"] = "forward"

    @model_validator(mode="after")
    def _reverse_is_prepaid(self):
        if self.order_type == "reverse" and self.payment_mode != "prepaid":
            raise ValueError("Reverse (return) shipments must be prepaid")
        return self


class SyncOrderResponse(BaseModel):
    success: bool
    order_number: Optional[str] = None
    message: str


class CreateOrderResponse(BaseModel):
    success: bool
    order_number: Optional[str] = None
    awb: Optional[str] = None
    courier: Optional[str] = None
    tracking_url: Optional[str] = None
    message: str


# ---------- Lookups ----------


class OrderQuery(BaseModel):
    start_date: Optional[date] = Field(None, description="From date (YYYY-MM-DD); optional when AWB numbers are given")
    end_date: Optional[date] = None
    awb_numbers: Optional[str] = Field(None, description="Comma-separated AWB numbers")
    order_no: Optional[str] = None
    page: int = Field(1, ge=1, description="50 orders per page")

    @model_validator(mode="after")
    def _need_range_or_awb(self):
        if not split_list(self.awb_numbers) and not (self.start_date and self.end_date):
            raise ValueError("Give start_date and end_date, or awb_numbers")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class OrderCountQuery(DateRange):
    awb_numbers: Optional[str] = Field(None, description="Comma-separated, max 25")
    order_no: Optional[str] = None

    @model_validator(mode="after")
    def _max_three_months(self):
        if self.end_date - self.start_date > timedelta(days=92):
            raise ValueError("The date range can be at most 3 months")
        if len(split_list(self.awb_numbers)) > 25:
            raise ValueError("At most 25 AWB numbers")
        return self


class AwbWindowQuery(BaseModel):
    start: datetime = Field(..., description="YYYY-MM-DDTHH:MM:SS")
    end: datetime = Field(..., description="At most 30 minutes after start")

    @model_validator(mode="after")
    def _max_thirty_minutes(self):
        if self.end < self.start:
            raise ValueError("end cannot be before start")
        if self.end - self.start > timedelta(minutes=30):
            raise ValueError("The window can be at most 30 minutes")
        return self


class OrderCharges(BaseModel):
    forward: Optional[float] = None
    rto: Optional[float] = None
    cod: Optional[float] = None
    gst: Optional[float] = None
    total: Optional[float] = None
    zone: Optional[str] = None
    weight: Optional[float] = None
    billed: bool = Field(..., description="False while iThink still shows these as unbilled (estimated)")


class Order(BaseModel):
    awb: Optional[str] = None
    order_number: Optional[str] = None
    sub_order: Optional[str] = None
    order_date: Optional[str] = None
    awb_created_date: Optional[str] = None
    total_amount: Optional[float] = None
    payment_mode: Optional[str] = None
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_email: Optional[str] = None
    customer_address: Optional[str] = None
    customer_pincode: Optional[str] = None
    courier: Optional[str] = None
    status: Optional[str] = None
    last_scan_at: Optional[str] = None
    expected_delivery_date: Optional[str] = None
    weight: Optional[float] = None
    products: List[Product] = []
    charges: Optional[OrderCharges] = None
    remittance_amount: Optional[float] = None
    pickup_address_id: Optional[int] = None
    return_address_id: Optional[int] = None


class OrderPagination(BaseModel):
    page: int
    per_page: int
    count: int
    has_next: bool


class OrderListResponse(BaseModel):
    orders: List[Order]
    pagination: OrderPagination


class OrderCountResponse(BaseModel):
    start_date: date
    end_date: date
    total: int


class AwbListResponse(BaseModel):
    total: int
    awbs: List[str]
    message: Optional[str] = None


# ---------- Actions ----------


class AwbListRequest(BaseModel):
    awb_numbers: List[str] = Field(..., min_length=1, max_length=100, examples=[["1369010531020"]])

    @field_validator("awb_numbers")
    @classmethod
    def _valid_awbs(cls, value: List[str]) -> List[str]:
        cleaned = list(dict.fromkeys(a.strip() for a in value if a and a.strip()))
        bad = [a for a in cleaned if not re.match(AWB_PATTERN, a)]
        if not cleaned or bad:
            raise ValueError(f"Invalid AWB number(s): {', '.join(bad) or 'none given'}")
        return cleaned


class CancelOrdersResponse(BaseModel):
    success: bool
    message: str
    results: List[AwbResult]


class UpdatePaymentRequest(BaseModel):
    awb_number: str = Field(..., pattern=AWB_PATTERN)


# ---------- Tracking ----------


class TrackingScan(BaseModel):
    status: Optional[str] = None
    status_code: Optional[str] = None
    location: Optional[str] = None
    remark: Optional[str] = None
    reason: Optional[str] = None
    date_time: Optional[str] = None


class Tracking(BaseModel):
    awb: str
    found: bool
    message: Optional[str] = None
    courier: Optional[str] = None
    order_type: Optional[str] = None
    order_number: Optional[str] = None
    payment: Optional[str] = None
    current_status: Optional[str] = None
    current_status_code: Optional[str] = Field(None, description="UD = undelivered / in progress, DL = delivered, CN = cancelled, RT = return to origin")
    cancel_status: Optional[str] = None
    expected_delivery_date: Optional[str] = None
    pickup_date: Optional[str] = None
    delivery_date: Optional[str] = None
    out_for_delivery_count: Optional[int] = None
    customer_name: Optional[str] = None
    customer_city: Optional[str] = None
    customer_pincode: Optional[str] = None
    last_scan: Optional[TrackingScan] = None
    scans: List[TrackingScan] = []


class TrackingResponse(BaseModel):
    total: int
    shipments: List[Tracking]
