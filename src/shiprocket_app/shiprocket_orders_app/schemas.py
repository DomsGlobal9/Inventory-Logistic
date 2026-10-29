from datetime import date, datetime
from typing import List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator
from src.config.order_config import MAX_ITEM_PRICE
from src.shiprocket_app.shiprocket_schemas import Pagination

OrderStatusGroup = Literal[
    "new", "on_hold", "ready_to_ship", "pickup_scheduled", "in_transit", "delivered", "cancelled", "rto", "returns"
]

PHONE = r"^\d{10}$"
PINCODE = r"^\d{6}$"
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


# ---------- Requests ----------

class CustomerAddress(BaseModel):
    first_name: str = Field(..., min_length=1, examples=["Ananya"])
    last_name: Optional[str] = Field(None, examples=["Rao"])
    address: str = Field(..., min_length=3, description="House / flat / street", examples=["Flat 402, Lake View Apartments"])
    address_2: Optional[str] = Field(None, examples=["Near Indiranagar Metro"])
    city: str = Field(..., min_length=1, max_length=30, examples=["Bengaluru"])
    state: str = Field(..., min_length=1, examples=["Karnataka"])
    country: str = Field("India", min_length=1)
    pincode: str = Field(..., pattern=PINCODE, examples=["560038"])
    email: Optional[str] = Field(None, pattern=EMAIL, description="Required for billing", examples=["ananya@example.com"])
    phone: str = Field(..., pattern=PHONE, examples=["9876543210"])


class OrderItem(BaseModel):
    name: str = Field(..., min_length=1, examples=["Silk Saree - Maroon"])
    sku: Optional[str] = Field(None, max_length=50, description="Product code. Generated from the name when empty", examples=["SAR-MAR-001"])
    units: int = Field(..., ge=1, examples=[1])
    selling_price: float = Field(..., ge=0, le=MAX_ITEM_PRICE, description=f"Price per unit in ₹, GST inclusive, at most ₹{MAX_ITEM_PRICE:g}", examples=[1])
    discount: Optional[float] = Field(None, ge=0, description="Discount in ₹")
    tax: Optional[float] = Field(None, ge=0, description="Tax percentage")
    hsn: Optional[str] = Field(None, description="HSN code")


class OrderRequest(BaseModel):
    """Body for creating and updating a custom order."""

    channel_order_id: str = Field(..., min_length=1, max_length=50, description="Your own order number (e.g. CRM order ID). Must be unique per order", examples=["SCZ-1001"])
    order_date: Optional[Union[datetime, date]] = Field(None, description="Defaults to now")
    pickup_location: str = Field(..., min_length=1, description="Name of an existing pickup location", examples=["Primary"])
    billing: CustomerAddress
    shipping: Optional[CustomerAddress] = Field(None, description="Leave empty when shipping to the billing address")
    items: List[OrderItem] = Field(..., min_length=1)
    payment_method: Literal["COD", "Prepaid"]
    shipping_charges: float = Field(0, ge=0)
    giftwrap_charges: float = Field(0, ge=0)
    transaction_charges: float = Field(0, ge=0)
    total_discount: float = Field(0, ge=0)
    sub_total: Optional[float] = Field(None, ge=0, description="Defaults to Σ(units × selling_price) − total_discount")
    length: float = Field(..., gt=0.5, description="cm", examples=[30])
    breadth: float = Field(..., gt=0.5, description="cm", examples=[25])
    height: float = Field(..., gt=0.5, description="cm", examples=[5])
    weight: float = Field(..., gt=0, description="kg", examples=[0.5])
    reseller_name: Optional[str] = Field(None, description="Name printed as sender on the label (e.g. boutique name)")
    invoice_number: Optional[str] = None
    customer_gstin: Optional[str] = None

    @model_validator(mode="after")
    def billing_needs_email(self):
        if not self.billing.email:
            raise ValueError("billing.email is required")
        return self


class CancelOrdersRequest(BaseModel):
    order_ids: List[int] = Field(..., min_length=1, description="Shiprocket order IDs", examples=[[16178831]])


class ChangePickupLocationRequest(BaseModel):
    order_ids: List[int] = Field(..., min_length=1, description="Shiprocket order IDs", examples=[[16178831]])
    pickup_location: str = Field(..., min_length=1, description="Existing pickup location name", examples=["Primary"])


class UpdateDeliveryAddressRequest(BaseModel):
    customer_name: str = Field(..., min_length=1, examples=["Ananya Rao"])
    phone: str = Field(..., pattern=PHONE, examples=["9876543210"])
    address: str = Field(..., min_length=3, examples=["Flat 402, Lake View Apartments"])
    address_2: Optional[str] = None
    city: str = Field(..., min_length=1, examples=["Bengaluru"])
    state: str = Field(..., min_length=1, examples=["Karnataka"])
    country: str = Field("India", min_length=1)
    pincode: str = Field(..., pattern=PINCODE, examples=["560038"])
    email: Optional[str] = Field(None, pattern=EMAIL)
    alternate_phone: Optional[str] = Field(None, pattern=PHONE)


class BulkUpdateDeliveryAddressRequest(BaseModel):
    order_ids: List[int] = Field(..., min_length=1, max_length=100, description="Shiprocket order IDs", examples=[[16161616, 16161617]])
    address: UpdateDeliveryAddressRequest


class OrderListQuery(BaseModel):
    page: int = Field(1, ge=1)
    per_page: int = Field(20, ge=1, le=100)
    sort: Optional[Literal["ASC", "DESC"]] = None
    sort_by: Optional[Literal["id", "status"]] = None
    from_date: Optional[date] = Field(None, description="Created on/after (YYYY-MM-DD)")
    to_date: Optional[date] = Field(None, description="Created on/before (YYYY-MM-DD)")
    filter_by: Optional[Literal["status", "payment_method", "delivery_country", "channel_order_id"]] = None
    filter: Optional[str] = Field(None, description="Value for filter_by")
    search: Optional[str] = Field(None, description="AWB or your order number")
    pickup_location: Optional[str] = None
    status: Optional[OrderStatusGroup] = Field(
        None, description="Status tab. Filters the latest orders by status group (see ORDER_STATUS_GROUPS)"
    )


# ---------- Responses ----------

class OrderProduct(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Optional[str] = None
    sku: Optional[str] = None
    quantity: Optional[int] = None
    selling_price: Optional[float] = None


class OrderShipment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[int] = None
    awb: Optional[str] = None
    courier: Optional[str] = None
    weight: Optional[float] = None
    dimensions: Optional[str] = None
    pickup_scheduled_date: Optional[str] = None
    etd: Optional[str] = None
    delivered_date: Optional[str] = None


class OrderSummary(BaseModel):
    id: Optional[int] = Field(None, description="Shiprocket order ID")
    channel_order_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    pickup_location: Optional[str] = None
    payment_method: Optional[str] = None
    total: Optional[float] = None
    status: Optional[str] = None
    status_code: Optional[int] = None
    created_at: Optional[str] = None
    products: List[OrderProduct] = []
    shipments: List[OrderShipment] = []


class OrderDetail(OrderSummary):
    customer_address: Optional[str] = None
    customer_address_2: Optional[str] = None
    customer_city: Optional[str] = None
    customer_state: Optional[str] = None
    customer_pincode: Optional[str] = None
    customer_country: Optional[str] = None
    order_date: Optional[str] = None
    net_total: Optional[float] = None
    sub_total: Optional[float] = None
    tax: Optional[float] = None
    discount: Optional[float] = None


class OrderListResponse(BaseModel):
    orders: List[OrderSummary]
    pagination: Pagination


class CreateOrderResponse(BaseModel):
    order_id: Optional[int] = Field(None, description="Shiprocket order ID — save it for later calls")
    shipment_id: Optional[int] = None
    channel_order_id: str
    status: Optional[str] = None
    status_code: Optional[int] = None
    awb_code: Optional[str] = None
    courier_company_id: Optional[int] = None
    courier_name: Optional[str] = None
    sub_total: float
    message: str


class UpdateOrderResponse(BaseModel):
    success: bool
    partially_updated: bool = False
    not_updated_fields: List[str] = []
    message: str


class ActionResponse(BaseModel):
    success: bool = True
    message: str


class FailedOrder(BaseModel):
    order_id: int
    message: str


class BulkActionResponse(BaseModel):
    success: bool = Field(..., description="True when every order was updated")
    updated: List[int]
    failed: List[FailedOrder] = []
    message: str
