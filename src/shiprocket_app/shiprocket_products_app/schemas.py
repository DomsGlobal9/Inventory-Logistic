from typing import List, Literal, Optional
from pydantic import BaseModel, Field
from src.shiprocket_app.shiprocket_schemas import PageQuery, Pagination


class CatalogQuery(PageQuery):
    sort: Optional[Literal["ASC", "DESC"]] = None
    sort_by: Optional[Literal["id", "sku", "name"]] = None


class Product(BaseModel):
    id: Optional[int] = Field(None, description="Shiprocket product ID")
    sku: Optional[str] = None
    name: Optional[str] = None
    category_name: Optional[str] = None
    hsn: Optional[str] = None
    mrp: Optional[float] = None
    cost_price: Optional[float] = None
    quantity: Optional[int] = None
    weight: Optional[str] = Field(None, description="As Shiprocket shows it, e.g. '0.5 Kg'")
    dimensions: Optional[str] = None
    status: Optional[str] = None
    type: Optional[str] = None
    created_at: Optional[str] = None


class ProductListResponse(BaseModel):
    products: List[Product]
    pagination: Pagination


class InventoryItem(BaseModel):
    id: Optional[int] = None
    sku: Optional[str] = None
    name: Optional[str] = None
    category_name: Optional[str] = None
    total_quantity: Optional[int] = None
    available_quantity: Optional[int] = None
    blocked_quantity: Optional[int] = Field(None, description="Reserved by open orders")
    updated_on: Optional[str] = None


class InventoryResponse(BaseModel):
    inventory: List[InventoryItem]
    pagination: Pagination
