from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str
from src.shiprocket_app.shiprocket_schemas import data_list, data_object, parse_pagination
from src.shiprocket_app.shiprocket_products_app.repository import ShiprocketProductsRepository
from src.shiprocket_app.shiprocket_products_app.schemas import CatalogQuery


def _format_product(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "sku": to_str(raw.get("sku")),
        "name": to_str(raw.get("name")),
        "category_name": to_str(raw.get("category_name")),
        "hsn": to_str(raw.get("hsn")),
        "mrp": to_float(raw.get("mrp")),
        "cost_price": to_float(raw.get("cost_price")),
        "quantity": to_int(raw.get("quantity")),
        "weight": to_str(raw.get("weight")),
        "dimensions": to_str(raw.get("dimensions")),
        "status": to_str(raw.get("status")),
        "type": to_str(raw.get("type")),
        "created_at": to_str(raw.get("created_at")),
    }


def _format_inventory(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "sku": to_str(raw.get("sku")),
        "name": to_str(raw.get("name")),
        "category_name": to_str(raw.get("category_name")),
        "total_quantity": to_int(raw.get("total_quantity")),
        "available_quantity": to_int(raw.get("available_quantity")),
        "blocked_quantity": to_int(raw.get("blocked_quantity")),
        "updated_on": to_str(raw.get("updated_on")),
    }


class ShiprocketProductsService:
    def __init__(self, repository: Optional[ShiprocketProductsRepository] = None):
        self.repository = repository or ShiprocketProductsRepository()

    async def list_products(self, query: CatalogQuery) -> Dict[str, Any]:
        payload = await self.repository.list_products(query.model_dump(exclude_none=True))
        products = [_format_product(p) for p in data_list(payload)]
        meta = payload.get("meta") if isinstance(payload, dict) else None
        return {"products": products, "pagination": parse_pagination(meta, query.page, query.per_page, len(products))}

    async def get_product(self, product_id: int) -> Dict[str, Any]:
        try:
            data = data_object(await self.repository.get_product(product_id))
        except ShiprocketAPIError as exc:
            # Shiprocket: 400 "This product is either inactive or does not exist"
            if exc.status_code in (400, 404):
                raise ShiprocketAPIError(404, f"Product {product_id} not found or inactive", exc.payload) from exc
            raise
        if data is None:
            raise ShiprocketAPIError(404, f"Product {product_id} not found or inactive")
        return _format_product(data)

    async def list_inventory(self, query: CatalogQuery) -> Dict[str, Any]:
        payload = await self.repository.list_inventory(query.model_dump(exclude_none=True))
        items = [_format_inventory(i) for i in data_list(payload)]
        meta = payload.get("meta") if isinstance(payload, dict) else None
        return {"inventory": items, "pagination": parse_pagination(meta, query.page, query.per_page, len(items))}


shiprocket_products_service = ShiprocketProductsService()
