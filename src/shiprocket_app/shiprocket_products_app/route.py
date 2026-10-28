from typing import Annotated
from fastapi import APIRouter, Path, Query
from src.shiprocket_app.shiprocket_products_app.controller import shiprocket_products_controller
from src.shiprocket_app.shiprocket_products_app.schemas import CatalogQuery, InventoryResponse, Product, ProductListResponse

# Products and their stock: /shiprocket/products and /shiprocket/inventory
router = APIRouter(tags=["Shiprocket Products & Inventory"])


@router.get("/products", response_model=ProductListResponse, summary="List products")
async def list_products(query: Annotated[CatalogQuery, Query()]):
    return await shiprocket_products_controller.list_products(query)


@router.get("/products/{product_id}", response_model=Product, summary="Product details")
async def get_product(product_id: Annotated[int, Path(..., ge=1, description="Shiprocket product ID")]):
    return await shiprocket_products_controller.get_product(product_id)


@router.get("/inventory", response_model=InventoryResponse, summary="Inventory (stock per SKU)")
async def list_inventory(query: Annotated[CatalogQuery, Query()]):
    return await shiprocket_products_controller.list_inventory(query)
