from datetime import date, datetime
from typing import List, Literal, Optional, Union
from pydantic import BaseModel, Field, model_validator
from src.shiprocket_app.shiprocket_schemas import PageQuery, Pagination
from src.shiprocket_app.shiprocket_orders_app.schemas import EMAIL, OrderItem, OrderSummary, PHONE, PINCODE


class ReturnAddress(BaseModel):
    first_name: str = Field(..., min_length=1, examples=["Ananya"])
    last_name: Optional[str] = None
    address: str = Field(..., min_length=3, examples=["Flat 402, Lake View Apartments"])
    address_2: Optional[str] = None
    city: str = Field(..., min_length=1, max_length=30, examples=["Bengaluru"])
    state: str = Field(..., min_length=1, examples=["Karnataka"])
    country: str = Field("India", min_length=1)
    pincode: str = Field(..., pattern=PINCODE, examples=["560038"])
    email: Optional[str] = Field(None, pattern=EMAIL, description="Required for the customer")
    phone: str = Field(..., pattern=PHONE, examples=["9876543210"])


class ReturnItem(OrderItem):
    return_reason: Optional[str] = Field(None, description="e.g. 'Size not as expected', 'Item is damaged', 'Changed my mind'")


class CreateReturnRequest(BaseModel):
    channel_order_id: str = Field(..., min_length=1, max_length=50, description="Unique number for this return, e.g. RET-SCZ-1001", examples=["RET-SCZ-1001"])
    order_date: Optional[Union[datetime, date]] = Field(None, description="Defaults to now")
    customer: ReturnAddress = Field(..., description="Where the courier picks the parcel up (the customer)")
    return_to: ReturnAddress = Field(..., description="Where the parcel goes back to (the boutique)")
    items: List[ReturnItem] = Field(..., min_length=1)
    payment_method: Literal["Prepaid", "COD"] = "Prepaid"
    total_discount: float = Field(0, ge=0)
    sub_total: Optional[float] = Field(None, ge=0, description="Defaults to Σ(units × selling_price) − total_discount")
    length: float = Field(..., gt=0.5, description="cm")
    breadth: float = Field(..., gt=0.5, description="cm")
    height: float = Field(..., gt=0.5, description="cm")
    weight: float = Field(..., gt=0, description="kg")

    @model_validator(mode="after")
    def customer_needs_email(self):
        if not self.customer.email:
            raise ValueError("customer.email is required")
        return self


class ReturnListQuery(PageQuery):
    from_date: Optional[date] = Field(None, description="YYYY-MM-DD")
    to_date: Optional[date] = Field(None, description="YYYY-MM-DD")


class ReturnListResponse(BaseModel):
    returns: List[OrderSummary]
    pagination: Pagination


class CreateReturnResponse(BaseModel):
    order_id: Optional[int] = Field(None, description="Shiprocket return order ID")
    shipment_id: Optional[int] = None
    channel_order_id: str
    status: Optional[str] = None
    status_code: Optional[int] = None
    sub_total: float
    message: str
