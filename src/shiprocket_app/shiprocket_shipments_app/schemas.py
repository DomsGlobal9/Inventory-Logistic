from typing import List, Literal, Optional
from pydantic import BaseModel, Field
from src.shiprocket_app.shiprocket_schemas import PageQuery, Pagination


class ShipmentListQuery(PageQuery):
    sort: Optional[Literal["ASC", "DESC"]] = None


class ShipmentProduct(BaseModel):
    name: Optional[str] = None
    sku: Optional[str] = None
    quantity: Optional[int] = None


class ShipmentSummary(BaseModel):
    id: Optional[int] = Field(None, description="Shiprocket shipment ID")
    order_id: Optional[int] = Field(None, description="Shiprocket order ID")
    awb: Optional[str] = None
    status: Optional[str] = None
    payment_method: Optional[str] = None
    created_at: Optional[str] = None
    products: List[ShipmentProduct] = []


class ShipmentListResponse(BaseModel):
    shipments: List[ShipmentSummary]
    pagination: Pagination


class ShippingAddress(BaseModel):
    address: Optional[str] = None
    address_2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    country: Optional[str] = None


class ShipmentDetail(BaseModel):
    id: Optional[int] = None
    order_id: Optional[int] = None
    status_code: Optional[int] = None
    status: Optional[str] = Field(None, description="Status name for status_code")
    courier: Optional[str] = None
    awb: Optional[str] = None
    awb_assign_date: Optional[str] = None
    pickup_generated_date: Optional[str] = None
    method: Optional[str] = None
    weight: Optional[float] = None
    dimensions: Optional[str] = None
    quantity: Optional[int] = None
    cost: Optional[float] = Field(None, description="Freight charged by Shiprocket (₹)")
    cod_charges: Optional[float] = None
    total: Optional[float] = Field(None, description="Order value (₹)")
    shipping_address: Optional[ShippingAddress] = None
    shipped_date: Optional[str] = None
    delivered_date: Optional[str] = None
    returned_date: Optional[str] = None
    label_url: Optional[str] = None
    manifest_url: Optional[str] = None
    created_at: Optional[str] = None
