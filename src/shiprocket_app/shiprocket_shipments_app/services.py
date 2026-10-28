from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str
from src.shiprocket_app.shiprocket_schemas import data_list, data_object, parse_pagination
from src.shiprocket_app.shiprocket_shipments_app.repository import ShiprocketShipmentsRepository
from src.shiprocket_app.shiprocket_shipments_app.schemas import ShipmentListQuery

# Shipment status codes from the Shiprocket docs (the details endpoint returns only the number).
SHIPMENT_STATUS = {
    1: "AWB Assigned", 2: "Label Generated", 3: "Pickup Scheduled", 4: "Pickup Queued", 5: "Manifest Generated",
    6: "Shipped", 7: "Delivered", 8: "Cancelled", 9: "RTO Initiated", 10: "RTO Delivered", 11: "Pending",
    12: "Lost", 13: "Pickup Error", 14: "RTO Acknowledged", 15: "Pickup Rescheduled", 16: "Cancellation Requested",
    17: "Out For Delivery", 18: "In Transit", 19: "Out For Pickup", 20: "Pickup Exception", 21: "Undelivered",
    22: "Delayed", 23: "Partial Delivered", 24: "Destroyed", 25: "Damaged", 26: "Fulfilled", 27: "Pickup Booked",
    38: "Reached at Destination Hub", 39: "Misrouted", 40: "RTO NDR", 41: "RTO Out For Delivery", 42: "Picked Up",
    43: "Self Fulfilled", 44: "Disposed Off", 45: "Cancelled Before Dispatched", 46: "RTO In Transit",
    47: "QC Failed", 48: "Reached Warehouse", 49: "Custom Cleared", 50: "In Flight", 51: "Handover to Courier",
    52: "Shipment Booked",
}


def _format_summary(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "order_id": to_int(raw.get("order_id")),
        "awb": to_str(raw.get("awb")),
        "status": to_str(raw.get("status")),
        "payment_method": to_str(raw.get("payment_method")),
        "created_at": to_str(raw.get("created_at")),
        "products": [
            {"name": to_str(p.get("name")), "sku": to_str(p.get("sku")), "quantity": to_int(p.get("quantity"))}
            for p in raw.get("products") or [] if isinstance(p, dict)
        ],
    }


def _date_text(value: Any) -> Optional[str]:
    """Shiprocket sends some dates as {"date": "2019-07-31 12:37:41.000000", ...}."""
    if isinstance(value, dict):
        value = value.get("date")
    text = to_str(value)
    return text.split(".")[0] if text else None


def _format_detail(raw: Dict[str, Any]) -> Dict[str, Any]:
    status_code = to_int(raw.get("status"))
    address = raw.get("shipping_address") if isinstance(raw.get("shipping_address"), dict) else None
    return {
        "id": to_int(raw.get("id")),
        "order_id": to_int(raw.get("order_id")),
        "status_code": status_code,
        "status": SHIPMENT_STATUS.get(status_code) if status_code is not None else None,
        "courier": to_str(raw.get("courier")),
        "awb": to_str(raw.get("awb")),
        "awb_assign_date": _date_text(raw.get("awb_assign_date")),
        "pickup_generated_date": _date_text(raw.get("pickup_generated_date")),
        "method": to_str(raw.get("method")),
        "weight": to_float(raw.get("weight")),
        "dimensions": to_str(raw.get("dimensions")),
        "quantity": to_int(raw.get("quantity")),
        "cost": to_float(raw.get("cost")),
        "cod_charges": to_float(raw.get("cod_charges")),
        "total": to_float(raw.get("total")),
        "shipping_address": {k: to_str(address.get(k)) for k in ("address", "address_2", "city", "state", "pincode", "country")} if address else None,
        "shipped_date": _date_text(raw.get("shipped_date")),
        "delivered_date": _date_text(raw.get("delivered_date")),
        "returned_date": _date_text(raw.get("returned_date")),
        "label_url": to_str(raw.get("label_url")),
        "manifest_url": to_str(raw.get("manifest_url")),
        "created_at": _date_text(raw.get("created_at")),
    }


class ShiprocketShipmentsService:
    def __init__(self, repository: Optional[ShiprocketShipmentsRepository] = None):
        self.repository = repository or ShiprocketShipmentsRepository()

    async def list_shipments(self, query: ShipmentListQuery) -> Dict[str, Any]:
        payload = await self.repository.list_shipments(query.model_dump(exclude_none=True))
        shipments = [_format_summary(s) for s in data_list(payload)]
        meta = payload.get("meta") if isinstance(payload, dict) else None
        return {"shipments": shipments, "pagination": parse_pagination(meta, query.page, query.per_page, len(shipments))}

    async def get_shipment(self, shipment_id: int) -> Dict[str, Any]:
        data = data_object(await self.repository.get_shipment(shipment_id))
        if data is None:  # Shiprocket answers an unknown ID with 200 and an empty body
            raise ShiprocketAPIError(404, f"Shipment {shipment_id} not found")
        return _format_detail(data)


shiprocket_shipments_service = ShiprocketShipmentsService()
