from datetime import datetime
from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_parsers import to_int, to_str
from src.shiprocket_app.shiprocket_schemas import data_list, parse_pagination
from src.shiprocket_app.shiprocket_orders_app.services import build_order_items, format_order_summary
from src.shiprocket_app.shiprocket_returns_app.repository import ShiprocketReturnsRepository
from src.shiprocket_app.shiprocket_returns_app.schemas import CreateReturnRequest, ReturnAddress, ReturnListQuery


def _address_fields(prefix: str, address: ReturnAddress) -> Dict[str, Any]:
    return {
        f"{prefix}_customer_name": address.first_name,
        f"{prefix}_last_name": address.last_name,
        f"{prefix}_address": address.address,
        f"{prefix}_address_2": address.address_2,
        f"{prefix}_city": address.city,
        f"{prefix}_state": address.state,
        f"{prefix}_country": address.country,
        f"{prefix}_pincode": address.pincode,
        f"{prefix}_email": address.email,
        f"{prefix}_phone": address.phone,
    }


def build_return_payload(request: CreateReturnRequest) -> Dict[str, Any]:
    """Our body -> Shiprocket's: the customer is the pickup_* side, the boutique is the shipping_* side."""
    order_date = request.order_date or datetime.now()
    items_total = sum(item.units * item.selling_price for item in request.items)
    payload: Dict[str, Any] = {
        "order_id": request.channel_order_id,
        "order_date": order_date.strftime("%Y-%m-%d %H:%M") if isinstance(order_date, datetime) else order_date.isoformat(),
        **_address_fields("pickup", request.customer),
        **_address_fields("shipping", request.return_to),
        "order_items": build_order_items(request.items),
        "payment_method": request.payment_method.upper(),
        "total_discount": request.total_discount,
        "sub_total": request.sub_total if request.sub_total is not None else round(max(items_total - request.total_discount, 0), 2),
        "length": request.length,
        "breadth": request.breadth,
        "height": request.height,
        "weight": request.weight,
    }
    return {k: v for k, v in payload.items() if v is not None}


class ShiprocketReturnsService:
    def __init__(self, repository: Optional[ShiprocketReturnsRepository] = None):
        self.repository = repository or ShiprocketReturnsRepository()

    async def create_return(self, request: CreateReturnRequest) -> Dict[str, Any]:
        payload = build_return_payload(request)
        result = await self.repository.create_return(payload)
        if not isinstance(result, dict) or not result.get("order_id"):
            message = result.get("message") if isinstance(result, dict) else None
            raise ShiprocketUnavailableError(message or "Unexpected create return response from Shiprocket")
        return {
            "order_id": to_int(result.get("order_id")),
            "shipment_id": to_int(result.get("shipment_id")),
            "channel_order_id": request.channel_order_id,
            "status": to_str(result.get("status")),
            "status_code": to_int(result.get("status_code")),
            "sub_total": payload["sub_total"],
            "message": f"Return {request.channel_order_id} created in Shiprocket",
        }

    async def list_returns(self, query: ReturnListQuery) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page": query.page, "per_page": query.per_page}
        if query.from_date:
            params["from"] = query.from_date.isoformat()
        if query.to_date:
            params["to"] = query.to_date.isoformat()
        payload = await self.repository.list_returns(params)
        returns = [format_order_summary(r) for r in data_list(payload)]
        meta = payload.get("meta") if isinstance(payload, dict) else None
        return {"returns": returns, "pagination": parse_pagination(meta, query.page, query.per_page, len(returns))}


shiprocket_returns_service = ShiprocketReturnsService()
