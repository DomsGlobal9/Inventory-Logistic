from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_errors import is_no_data
from src.ithink_app.ithink_schemas import join_address, parse_products
from src.ithink_app.ithink_store_app.repository import IThinkStoreRepository
from src.ithink_app.ithink_store_app.schemas import PLATFORMS, StoreOrderListQuery
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str


def _format_store(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "name": to_str(raw.get("store_name")),
        "mobile": to_str(raw.get("mobile_no") or raw.get("mobile")),
        "email": to_str(raw.get("store_email")),
        "website": to_str(raw.get("store_website_name")),
        "url": to_str(raw.get("store_url")),
        "platform": to_str(raw.get("platform_name")),
    }


def _format_store_order(key: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "order_number": to_str(raw.get("order_number")) or key,
        "order_id": to_str(raw.get("order_id")),
        "awb": to_str(raw.get("awb_no")),
        "order_date": to_str(raw.get("order_date")),
        "total_amount": to_float(raw.get("total_amount")),
        "payment_mode": to_str(raw.get("payment_mode")),
        "customer_name": to_str(raw.get("billing_name") or raw.get("customer_name")),
        "customer_phone": to_str(raw.get("customer_phone")),
        "customer_email": to_str(raw.get("customer_email")),
        "customer_address": join_address(raw.get("customer_address1"), raw.get("customer_address2"), raw.get("customer_city"), raw.get("customer_state")),
        "customer_pincode": to_str(raw.get("customer_pincode")),
        "weight": to_float(raw.get("weight")),
        "products": parse_products(raw.get("products")),
        "pickup_address_id": to_int(raw.get("pickup_address_id")),
        "return_address_id": to_int(raw.get("return_address_id")),
        "store_id": to_int(raw.get("store_id")),
    }


class IThinkStoreService:
    def __init__(self, repository: Optional[IThinkStoreRepository] = None):
        self.repository = repository or IThinkStoreRepository()

    @staticmethod
    def list_platforms() -> List[Dict[str, Any]]:
        return [{"id": pid, "name": name} for pid, name in PLATFORMS.items()]

    async def list_stores(self, store_id: Optional[int] = None) -> Dict[str, Any]:
        try:
            payload = await self.repository.get_stores(store_id)
        except Exception as exc:
            if is_no_data(exc):
                return {"total": 0, "stores": []}
            raise
        data = payload.get("data")
        stores = [_format_store(row) for row in data if isinstance(row, dict)] if isinstance(data, list) else []
        return {"total": len(stores), "stores": stores}

    async def list_store_orders(self, query: StoreOrderListQuery) -> Dict[str, Any]:
        try:
            payload = await self.repository.get_order_list(query)
        except Exception as exc:
            if is_no_data(exc):
                return {"platform_id": query.platform_id, "total": 0, "order_numbers": [], "message": exc.message}
            raise
        data = payload.get("data")
        numbers = [str(n) for n in data if n not in (None, "")] if isinstance(data, list) else []
        return {"platform_id": query.platform_id, "total": len(numbers), "order_numbers": numbers, "message": None}

    async def store_order_details(self, platform_id: int, order_numbers: List[str]) -> Dict[str, Any]:
        payload = await self.repository.get_order_details(platform_id, order_numbers)
        data = payload.get("data")
        orders = [_format_store_order(str(k), v) for k, v in data.items() if isinstance(v, dict)] if isinstance(data, dict) else []
        return {"platform_id": platform_id, "total": len(orders), "orders": orders}


ithink_store_service = IThinkStoreService()
