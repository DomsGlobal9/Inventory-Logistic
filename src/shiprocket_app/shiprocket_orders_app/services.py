import asyncio
import re
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str
from src.shiprocket_app.shiprocket_orders_app.repository import ShiprocketOrdersRepository
from src.shiprocket_app.shiprocket_orders_app.schemas import (
    CustomerAddress,
    OrderItem,
    OrderListQuery,
    OrderRequest,
    UpdateDeliveryAddressRequest,
)

SKU_MAX_LENGTH = 50
BULK_CONCURRENCY = 5  # parallel Shiprocket calls for bulk address updates

# Status tabs. Shiprocket's list API has no documented status filter values, so we group its status text ourselves.
ORDER_STATUS_GROUPS: Dict[str, set] = {
    "new": {"NEW", "UNFULFILLABLE", "INVOICED"},
    "on_hold": {"ON HOLD", "HOLD", "PENDING"},
    "ready_to_ship": {"READY TO SHIP", "AWB ASSIGNED", "LABEL GENERATED", "MANIFEST GENERATED", "PICKUP QUEUED", "SHIPMENT BOOKED"},
    "pickup_scheduled": {"PICKUP SCHEDULED", "PICKUP GENERATED", "PICKUP RESCHEDULED", "OUT FOR PICKUP", "PICKUP BOOKED", "PICKUP ERROR", "PICKUP EXCEPTION"},
    "in_transit": {"SHIPPED", "IN TRANSIT", "PICKED UP", "OUT FOR DELIVERY", "REACHED AT DESTINATION", "REACHED AT DESTINATION HUB",
                   "DELAYED", "MISROUTED", "UNDELIVERED", "REACHED WAREHOUSE", "IN FLIGHT", "HANDOVER TO COURIER"},
    "delivered": {"DELIVERED", "PARTIAL DELIVERED", "FULFILLED", "SELF FULFILLED"},
    "cancelled": {"CANCELED", "CANCELLED", "CANCELLATION REQUESTED", "CANCELLED BEFORE DISPATCHED"},
}
STATUS_SCAN_PER_PAGE = 100
STATUS_SCAN_MAX_PAGES = 10  # status tabs look at the latest 1000 orders


def status_group(status: Optional[str]) -> Optional[str]:
    """'Canceled' / 'CANCELLED' -> 'cancelled', 'RTO_IN_TRANSIT' -> 'rto', 'RETURN PENDING' -> 'returns'."""
    text = re.sub(r"[\s_]+", " ", (status or "").upper()).strip()
    if text.startswith("RTO"):
        return "rto"
    if "RETURN" in text:
        return "returns"
    return next((group for group, names in ORDER_STATUS_GROUPS.items() if text in names), None)


# ---------- Request mapping (our API -> Shiprocket) ----------

def _address_fields(prefix: str, address: CustomerAddress) -> Dict[str, Any]:
    fields = {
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
    return {k: v for k, v in fields.items() if v is not None}


def sku_from_name(name: str) -> str:
    """'Silk Saree - Maroon' -> 'SILK-SAREE-MAROON'. Same name always gives the same SKU."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", "-", ascii_name.upper()).strip("-")[:SKU_MAX_LENGTH].rstrip("-")


def build_order_items(items: List[OrderItem]) -> List[Dict[str, Any]]:
    """Shiprocket requires a SKU per item: keep the given one, otherwise generate it (unique within the order)."""
    used: set = set()
    result = []
    for index, item in enumerate(items, start=1):
        data = item.model_dump(exclude_none=True)
        given = (item.sku or "").strip()
        sku = given or sku_from_name(item.name) or f"ITEM-{index}"
        if not given:
            base, n = sku, 2
            while sku in used:
                suffix = f"-{n}"
                sku, n = base[: SKU_MAX_LENGTH - len(suffix)] + suffix, n + 1
        used.add(sku)
        data["sku"] = sku
        result.append(data)
    return result


def build_delivery_address_payload(order_id: int, request: UpdateDeliveryAddressRequest) -> Dict[str, Any]:
    payload = {
        "order_id": order_id,
        "shipping_customer_name": request.customer_name,
        "shipping_phone": request.phone,
        "shipping_address": request.address,
        "shipping_address_2": request.address_2,
        "shipping_city": request.city,
        "shipping_state": request.state,
        "shipping_country": request.country,
        "shipping_pincode": request.pincode,
        "shipping_email": request.email,
        "billing_alternate_phone": request.alternate_phone,
    }
    return {k: v for k, v in payload.items() if v is not None}


def _error_message(exc: Exception) -> str:
    """One readable line, including Shiprocket's field errors (e.g. 'order_id: The selected order id is invalid.')."""
    if isinstance(exc, ShiprocketAPIError) and isinstance(exc.payload, dict) and isinstance(exc.payload.get("errors"), dict):
        details = [f"{field}: {' '.join(map(str, msgs if isinstance(msgs, list) else [msgs]))}" for field, msgs in exc.payload["errors"].items()]
        return "; ".join(details) or exc.message
    return getattr(exc, "message", None) or str(exc)


def calculate_sub_total(request: OrderRequest) -> float:
    if request.sub_total is not None:
        return request.sub_total
    items_total = sum(item.units * item.selling_price for item in request.items)
    return round(max(items_total - request.total_discount, 0), 2)


def build_order_payload(request: OrderRequest) -> Dict[str, Any]:
    order_date = request.order_date or datetime.now()
    payload: Dict[str, Any] = {
        "order_id": request.channel_order_id,
        "order_date": order_date.strftime("%Y-%m-%d %H:%M") if isinstance(order_date, datetime) else order_date.isoformat(),
        "pickup_location": request.pickup_location,
        **_address_fields("billing", request.billing),
        "shipping_is_billing": request.shipping is None,
        **(_address_fields("shipping", request.shipping) if request.shipping else {}),
        "order_items": build_order_items(request.items),
        "payment_method": request.payment_method,
        "shipping_charges": request.shipping_charges,
        "giftwrap_charges": request.giftwrap_charges,
        "transaction_charges": request.transaction_charges,
        "total_discount": request.total_discount,
        "sub_total": calculate_sub_total(request),
        "length": request.length,
        "breadth": request.breadth,
        "height": request.height,
        "weight": request.weight,
        "reseller_name": request.reseller_name,
        "invoice_number": request.invoice_number,
        "customer_gstin": request.customer_gstin,
    }
    return {k: v for k, v in payload.items() if v is not None}


# ---------- Response mapping (Shiprocket -> our API) ----------

def _as_list(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return [value] if isinstance(value, dict) else []


def _format_product(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": to_str(raw.get("name")),
        "sku": to_str(raw.get("channel_sku") or raw.get("sku")),
        "quantity": to_int(raw.get("quantity") or raw.get("units")),
        "selling_price": to_float(raw.get("selling_price") or raw.get("price")),
    }


def _format_shipment(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "awb": to_str(raw.get("awb") or raw.get("awb_code")),
        "courier": to_str(raw.get("courier") or raw.get("courier_name")),
        "weight": to_float(raw.get("weight")),
        "dimensions": to_str(raw.get("dimensions")),
        "pickup_scheduled_date": to_str(raw.get("pickup_scheduled_date")),
        "etd": to_str(raw.get("etd")),
        "delivered_date": to_str(raw.get("delivered_date")),
    }


def _format_summary(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "channel_order_id": to_str(raw.get("channel_order_id")),
        "customer_name": to_str(raw.get("customer_name")),
        "customer_email": to_str(raw.get("customer_email")),
        "customer_phone": to_str(raw.get("customer_phone")),
        "pickup_location": to_str(raw.get("pickup_location")),
        "payment_method": to_str(raw.get("payment_method")),
        "total": to_float(raw.get("total")),
        "status": to_str(raw.get("status")),
        "status_code": to_int(raw.get("status_code")),
        "created_at": to_str(raw.get("created_at")),
        "products": [_format_product(p) for p in _as_list(raw.get("products"))],
        "shipments": [_format_shipment(s) for s in _as_list(raw.get("shipments"))],
    }


def _format_detail(raw: Dict[str, Any]) -> Dict[str, Any]:
    detail = _format_summary(raw)
    for key in ("customer_address", "customer_address_2", "customer_city", "customer_state",
                "customer_pincode", "customer_country", "order_date"):
        detail[key] = to_str(raw.get(key))
    for key in ("net_total", "sub_total", "tax", "discount"):
        detail[key] = to_float(raw.get(key))
    # The details endpoint puts the full address text in pickup_location; the name (as in the list) is pickup_address.pickup_code.
    pickup_address = raw.get("pickup_address") if isinstance(raw.get("pickup_address"), dict) else {}
    detail["pickup_location"] = to_str(pickup_address.get("pickup_code")) or detail["pickup_location"]
    return detail


def _not_updated_fields(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


class ShiprocketOrdersService:
    def __init__(self, repository: Optional[ShiprocketOrdersRepository] = None):
        self.repository = repository or ShiprocketOrdersRepository()

    async def create_order(self, request: OrderRequest) -> Dict[str, Any]:
        payload = build_order_payload(request)
        result = await self.repository.create_order(payload)
        if not isinstance(result, dict) or not result.get("order_id"):
            message = result.get("message") if isinstance(result, dict) else None
            raise ShiprocketUnavailableError(message or "Unexpected create order response from Shiprocket")
        return {
            "order_id": to_int(result.get("order_id")),
            "shipment_id": to_int(result.get("shipment_id")),
            "channel_order_id": request.channel_order_id,
            "status": to_str(result.get("status")),
            "status_code": to_int(result.get("status_code")),
            "awb_code": to_str(result.get("awb_code")),
            "courier_company_id": to_int(result.get("courier_company_id")),
            "courier_name": to_str(result.get("courier_name")),
            "sub_total": payload["sub_total"],
            "message": f"Order {request.channel_order_id} created in Shiprocket",
        }

    async def update_order(self, request: OrderRequest) -> Dict[str, Any]:
        result = await self.repository.update_order(build_order_payload(request))
        result = result if isinstance(result, dict) else {}
        not_updated = _not_updated_fields(result.get("not_updated_fields"))
        return {
            "success": bool(result.get("success", True)),
            "partially_updated": bool(result.get("partially_update") or not_updated),
            "not_updated_fields": not_updated,
            "message": f"Order {request.channel_order_id} updated"
            + (" (Shiprocket only updates items, payment and dimensions)" if not_updated else ""),
        }

    async def cancel_orders(self, order_ids: List[int]) -> Dict[str, Any]:
        await self.repository.cancel_orders(order_ids)
        return {"success": True, "message": f"Cancelled {len(order_ids)} order(s)"}

    async def change_pickup_location(self, order_ids: List[int], pickup_location: str) -> Dict[str, Any]:
        result = await self.repository.change_pickup_location(order_ids, pickup_location)
        message = result.get("message") if isinstance(result, dict) else None
        return {"success": True, "message": message or f"Pickup location changed to {pickup_location}"}

    async def update_delivery_address(self, order_id: int, request: UpdateDeliveryAddressRequest) -> Dict[str, Any]:
        await self.repository.update_delivery_address(build_delivery_address_payload(order_id, request))
        return {"success": True, "message": f"Delivery address updated for order {order_id}"}

    async def update_delivery_address_bulk(self, order_ids: List[int], request: UpdateDeliveryAddressRequest) -> Dict[str, Any]:
        """Shiprocket updates one order per call, so call it for each order (a few at a time) and report per order."""
        order_ids = list(dict.fromkeys(order_ids))  # drop duplicates, keep order
        semaphore = asyncio.Semaphore(BULK_CONCURRENCY)

        async def update_one(order_id: int) -> None:
            async with semaphore:
                await self.repository.update_delivery_address(build_delivery_address_payload(order_id, request))

        results = await asyncio.gather(*(update_one(order_id) for order_id in order_ids), return_exceptions=True)
        errors = [r for r in results if isinstance(r, Exception)]
        if errors and len(errors) == len(order_ids):
            raise errors[0]  # nothing updated: return the real error status (e.g. 422 / 502)

        updated = [order_id for order_id, r in zip(order_ids, results) if not isinstance(r, Exception)]
        failed = [
            {"order_id": order_id, "message": _error_message(r)}
            for order_id, r in zip(order_ids, results)
            if isinstance(r, Exception)
        ]
        return {
            "success": not failed,
            "updated": updated,
            "failed": failed,
            "message": f"Updated {len(updated)} of {len(order_ids)} order(s)",
        }

    async def _fetch_page(self, params: Dict[str, Any]) -> tuple:
        payload = await self.repository.list_orders(params)
        if not isinstance(payload, dict):
            raise ShiprocketUnavailableError("Unexpected orders response from Shiprocket")
        orders = [_format_summary(o) for o in _as_list(payload.get("data"))]
        return orders, (payload.get("meta") or {}).get("pagination") or {}

    async def list_orders(self, query: OrderListQuery) -> Dict[str, Any]:
        params = query.model_dump(exclude_none=True, exclude={"from_date", "to_date", "status"})
        if query.from_date:
            params["from"] = query.from_date.isoformat()
        if query.to_date:
            params["to"] = query.to_date.isoformat()

        if query.status:
            return await self._list_by_status(query, params)

        orders, raw_pagination = await self._fetch_page(params)
        pagination = {
            "total": to_int(raw_pagination.get("total")) or len(orders),
            "count": to_int(raw_pagination.get("count")) or len(orders),
            "per_page": to_int(raw_pagination.get("per_page")) or query.per_page,
            "current_page": to_int(raw_pagination.get("current_page")) or query.page,
            "total_pages": to_int(raw_pagination.get("total_pages")) or 1,
        }
        return {"orders": orders, "pagination": pagination}

    async def _list_by_status(self, query: OrderListQuery, params: Dict[str, Any]) -> Dict[str, Any]:
        """Read the latest orders (up to STATUS_SCAN_MAX_PAGES pages), keep one status group, then page locally."""
        matches: List[Dict[str, Any]] = []
        page, total_pages = 1, 1
        while page <= min(total_pages, STATUS_SCAN_MAX_PAGES):
            orders, raw_pagination = await self._fetch_page({**params, "page": page, "per_page": STATUS_SCAN_PER_PAGE})
            matches += [o for o in orders if status_group(o["status"]) == query.status]
            total_pages = to_int(raw_pagination.get("total_pages")) or 1
            page += 1

        start = (query.page - 1) * query.per_page
        page_orders = matches[start:start + query.per_page]
        return {
            "orders": page_orders,
            "pagination": {
                "total": len(matches),
                "count": len(page_orders),
                "per_page": query.per_page,
                "current_page": query.page,
                "total_pages": max(1, -(-len(matches) // query.per_page)),
            },
        }

    async def get_order(self, order_id: int) -> Dict[str, Any]:
        try:
            payload = await self.repository.get_order(order_id)
        except ShiprocketAPIError as exc:
            # Shiprocket answers an unknown ID with 400 "Order ID not found"; report it as 404.
            if exc.status_code in (400, 404) and "not found" in exc.message.lower():
                raise ShiprocketAPIError(404, f"Order {order_id} not found", exc.payload) from exc
            raise

        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or not data:
            raise ShiprocketAPIError(404, f"Order {order_id} not found", payload)
        return _format_detail(data)

    async def export_orders(self) -> Dict[str, Any]:
        await self.repository.export_orders()
        return {"success": True, "message": "Export started. Shiprocket will email the CSV link to the API user's email."}


shiprocket_orders_service = ShiprocketOrdersService()
