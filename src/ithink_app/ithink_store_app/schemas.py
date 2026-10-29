from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from src.ithink_app.ithink_schemas import DateRange, Product

# iThink's platform_id values for connected sales channels.
PLATFORMS: Dict[int, str] = {
    2: "Shopify", 3: "Magento", 4: "WooCommerce", 5: "OpenCart", 6: "PrestaShop", 7: "Amazon India", 8: "eBay",
    9: "API V2", 10: "Sshopy", 11: "CS Cart", 12: "Ecwid", 13: "Bulk Upload V2", 14: "API V3", 15: "Create Order",
    16: "Etsy", 17: "BigCommerce", 19: "Zoho Commerce", 20: "Instamojo", 21: "API",
}


class Store(BaseModel):
    id: Optional[int] = None
    name: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    url: Optional[str] = None
    platform: Optional[str] = None


class StoreListResponse(BaseModel):
    total: int
    stores: List[Store]


class StoreOrderListQuery(DateRange):
    platform_id: int = Field(..., ge=1, description="Sales channel, e.g. 2 = Shopify, 4 = WooCommerce, 21 = API (see GET /ithink/stores/platforms)")


class StoreOrderListResponse(BaseModel):
    platform_id: int
    total: int
    order_numbers: List[str]
    message: Optional[str] = None


class StoreOrder(BaseModel):
    order_number: Optional[str] = None
    order_id: Optional[str] = Field(None, description="The channel's own order ID")
    awb: Optional[str] = None
    order_date: Optional[str] = None
    total_amount: Optional[float] = None
    payment_mode: Optional[str] = None
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_email: Optional[str] = None
    customer_address: Optional[str] = None
    customer_pincode: Optional[str] = None
    weight: Optional[float] = Field(None, description="As sent by the channel (often grams)")
    products: List[Product] = []
    pickup_address_id: Optional[int] = None
    return_address_id: Optional[int] = None
    store_id: Optional[int] = None


class StoreOrderDetailsResponse(BaseModel):
    platform_id: int
    total: int
    orders: List[StoreOrder]


class Platform(BaseModel):
    id: int
    name: str
