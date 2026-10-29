from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_client import IThinkAPIError, IThinkUnavailableError
from src.ithink_app.ithink_errors import is_no_data
from src.ithink_app.ithink_orders_app.repository import IThinkOrdersRepository
from src.ithink_app.ithink_orders_app.schemas import (
    AwbWindowQuery,
    CreateOrderRequest,
    OrderAddress,
    OrderCountQuery,
    OrderQuery,
    SyncOrderRequest,
)
from src.ithink_app.ithink_schemas import join_address, join_awbs, parse_products, parse_results, split_list
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str

ORDERS_PER_PAGE = 50  # fixed by iThink


def _num(value: Optional[float]) -> str:
    return "0" if value is None else f"{value:g}"


def _address(prefix: str, a: OrderAddress) -> Dict[str, str]:
    # Delivery fields are name/add/pin/…; billing fields are billing_name/billing_add/billing_pin/….
    fields = {
        "name": a.name, "company_name": a.company_name, "add": a.address, "add2": a.address_2, "add3": a.address_3,
        "pin": a.pincode, "city": a.city, "state": a.state, "country": a.country, "phone": a.phone,
        "alt_phone": a.alt_phone, "email": a.email,
    }
    return {f"{prefix}{key}": value or "" for key, value in fields.items()}


def build_shipment(request: SyncOrderRequest) -> Dict[str, Any]:
    cod = request.payment_mode == "cod"
    cod_amount = request.cod_amount if request.cod_amount is not None else (max(request.total_amount - request.advance_amount, 0) if cod else 0)
    shipment: Dict[str, Any] = {
        "order": request.order_number,
        "sub_order": request.sub_order or "",
        "order_date": request.order_date.strftime("%d-%m-%Y"),
        "total_amount": _num(request.total_amount),
        **_address("", request.customer),
        "is_billing_same_as_shipping": "no" if request.billing else "yes",
        **_address("billing_", request.billing or request.customer),
        "products": [
            {
                "product_name": p.name,
                "product_sku": p.sku or "",
                "product_quantity": str(p.quantity),
                "product_price": _num(p.price),
                "product_tax_rate": _num(p.tax_rate),  # iThink fails on "" ("Cannot assign null to … totalTax")
                "product_hsn_code": p.hsn_code,
                "product_discount": _num(p.discount),
            }
            for p in request.products
        ],
        "shipment_length": _num(request.length),
        "shipment_width": _num(request.width),
        "shipment_height": _num(request.height),
        "weight": _num(request.weight),
        "shipping_charges": _num(request.shipping_charges),
        "giftwrap_charges": _num(request.giftwrap_charges),
        "transaction_charges": _num(request.transaction_charges),
        "total_discount": _num(request.total_discount),
        "first_attemp_discount": _num(request.first_attempt_discount),  # iThink's spelling
        "cod_charges": _num(request.cod_charges),
        "advance_amount": _num(request.advance_amount),
        "cod_amount": _num(cod_amount),
        "payment_mode": "COD" if cod else "Prepaid",
        "reseller_name": request.reseller_name or "",
        "eway_bill_number": request.eway_bill_number or "",
        "gst_number": request.gst_number or "",
    }
    return shipment


def build_create_request(request: CreateOrderRequest) -> Dict[str, Any]:
    shipment = build_shipment(request)
    shipment["return_address_id"] = str(request.return_address_id or request.pickup_address_id)
    return {
        "shipments": [shipment],
        "pickup_address_id": str(request.pickup_address_id),
        "logistics": request.courier or "",
        "s_type": request.service_type or "",
        "order_type": "reverse" if request.order_type == "reverse" else "",
    }


def _first_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = payload.get("data")
    row = next((v for v in data.values() if isinstance(v, dict)), None) if isinstance(data, dict) else None
    if row is None:
        raise IThinkUnavailableError("Unexpected order response from iThink")
    if str(row.get("status", "")).lower() != "success":
        raise IThinkAPIError(400, to_str(row.get("remark")) or to_str(payload.get("html_message")) or "iThink did not accept the order", payload)
    return row


def _format_order(raw: Dict[str, Any]) -> Dict[str, Any]:
    billed = (to_float(raw.get("billed_total_charges")) or 0) > 0
    prefix = "billing" if billed else "unbilled"
    return {
        "awb": to_str(raw.get("awb_no")),
        "order_number": to_str(raw.get("order")),
        "sub_order": to_str(raw.get("sub_order")),
        "order_date": to_str(raw.get("order_date")),
        "awb_created_date": to_str(raw.get("awb_created_date")),
        "total_amount": to_float(raw.get("total_amount")),
        "payment_mode": to_str(raw.get("payment_mode")),
        "customer_name": to_str(raw.get("customer_name")),
        "customer_phone": to_str(raw.get("customer_phone")),
        "customer_email": to_str(raw.get("customer_email")),
        "customer_address": join_address(raw.get("customer_address1") or raw.get("customer_address"), raw.get("customer_address2"), raw.get("customer_city"), raw.get("customer_state")),
        "customer_pincode": to_str(raw.get("customer_pincode")),
        "courier": to_str(raw.get("logistic")),
        "status": to_str(raw.get("latest_courier_status")),
        "last_scan_at": to_str(raw.get("last_scan_datetime")),
        "expected_delivery_date": to_str(raw.get("expected_delivery_date")),
        "weight": to_float(raw.get("weight")),
        "products": parse_products(raw.get("products")),
        "charges": {
            "forward": to_float(raw.get(f"{prefix}_fwd_charges")),
            "rto": to_float(raw.get(f"{prefix}_rto_charges")),
            "cod": to_float(raw.get(f"{prefix}_cod_charges")),
            "gst": to_float(raw.get(f"{prefix}_gst_charges")),
            "total": to_float(raw.get("billed_total_charges" if billed else "unbilled_total_charges")),
            "zone": to_str(raw.get(f"{prefix}_zone")),
            "weight": to_float(raw.get(f"{prefix}_weight")),
            "billed": billed,
        },
        "remittance_amount": to_float(raw.get("remittance_amount")),
        "pickup_address_id": to_int(raw.get("pickup_address_id")),
        "return_address_id": to_int(raw.get("return_address_id")),
    }


def _scan(raw: Any, time_key: str) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict) or not raw:
        return None
    return {
        "status": to_str(raw.get("status")),
        "status_code": to_str(raw.get("status_code")),
        "location": to_str(raw.get("scan_location")),
        "remark": to_str(raw.get("remark")),
        "reason": to_str(raw.get("reason") or raw.get("status_reason")),
        "date_time": to_str(raw.get(time_key)),
    }


def _format_tracking(awb: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    found = str(raw.get("message", "success")).lower() == "success"
    details = raw.get("order_details") if isinstance(raw.get("order_details"), dict) else {}
    dates = raw.get("order_date_time") if isinstance(raw.get("order_date_time"), dict) else {}
    customer = raw.get("customer_details") if isinstance(raw.get("customer_details"), dict) else {}
    scans = [s for s in (_scan(r, "scan_date_time") for r in raw.get("scan_details") or []) if s]
    return {
        "awb": to_str(raw.get("awb_no")) or awb,
        "found": found,
        "message": None if found else to_str(raw.get("message")),
        "courier": to_str(raw.get("logistic")),
        "order_type": to_str(raw.get("order_type")),
        "order_number": to_str(details.get("order_number")),
        "payment": to_str(details.get("order_type")),
        "current_status": to_str(raw.get("current_status")),
        "current_status_code": to_str(raw.get("current_status_code")),
        "cancel_status": to_str(raw.get("cancel_status")),
        "expected_delivery_date": to_str(raw.get("expected_delivery_date")),
        "pickup_date": to_str(dates.get("pickup_date")),
        "delivery_date": to_str(dates.get("delivery_date")),
        "out_for_delivery_count": to_int(raw.get("ofd_count")),
        "customer_name": to_str(customer.get("customer_name")),
        "customer_city": to_str(customer.get("customer_city")),
        "customer_pincode": to_str(customer.get("customer_pincode")),
        "last_scan": _scan(raw.get("last_scan_details"), "status_date_time"),
        "scans": list(reversed(scans)),  # newest first
    }


class IThinkOrdersService:
    def __init__(self, repository: Optional[IThinkOrdersRepository] = None):
        self.repository = repository or IThinkOrdersRepository()

    async def create_order(self, request: CreateOrderRequest) -> Dict[str, Any]:
        row = _first_result(await self.repository.add_order(build_create_request(request)))
        awb = to_str(row.get("waybill"))
        return {
            "success": True,
            "order_number": to_str(row.get("refnum")) or request.order_number,
            "awb": awb,
            "courier": to_str(row.get("logistic_name")),
            "tracking_url": to_str(row.get("tracking_url")),
            "message": f"Order booked. AWB {awb}" if awb else "Order booked",
        }

    async def sync_order(self, request: SyncOrderRequest) -> Dict[str, Any]:
        row = _first_result(await self.repository.sync_order({"shipments": [build_shipment(request)]}))
        return {
            "success": True,
            "order_number": to_str(row.get("refnum")) or request.order_number,
            "message": to_str(row.get("remark")) or "Order synced to iThink",
        }

    async def list_orders(self, query: OrderQuery) -> Dict[str, Any]:
        data = {
            "awb_number_list": join_awbs(split_list(query.awb_numbers)),
            "order_no": query.order_no or "",
            "start_date": query.start_date.isoformat() if query.start_date else "",
            "end_date": query.end_date.isoformat() if query.end_date else "",
            "current_page": str(query.page),
        }
        try:
            payload = await self.repository.get_details(data)
        except Exception as exc:
            if not is_no_data(exc):
                raise
            payload = {}
        raw = payload.get("data")
        orders = [_format_order(o) for o in raw.values() if isinstance(o, dict)] if isinstance(raw, dict) else []
        return {
            "orders": orders,
            "pagination": {"page": query.page, "per_page": ORDERS_PER_PAGE, "count": len(orders), "has_next": len(orders) >= ORDERS_PER_PAGE},
        }

    async def count_orders(self, query: OrderCountQuery) -> Dict[str, Any]:
        data = {
            "awb_number_list": join_awbs(split_list(query.awb_numbers)),
            "order_no": query.order_no or "",
            "start_date": query.start_date.isoformat(),
            "end_date": query.end_date.isoformat(),
        }
        try:
            payload = await self.repository.get_count(data)
        except Exception as exc:
            if not is_no_data(exc):
                raise
            payload = {}
        return {"start_date": query.start_date, "end_date": query.end_date, "total": to_int(payload.get("total_count")) or 0}

    async def list_awbs(self, query: AwbWindowQuery) -> Dict[str, Any]:
        fmt = "%Y-%m-%d %H:%M:%S"
        try:
            payload = await self.repository.get_awbs({"start_date_time": query.start.strftime(fmt), "end_date_time": query.end.strftime(fmt)})
        except Exception as exc:
            if is_no_data(exc):
                return {"total": 0, "awbs": [], "message": exc.message}
            raise
        rows = payload.get("Awb list") or payload.get("awb_list") or payload.get("data") or []
        awbs = [str(r.get("airway_bill_no")) for r in rows if isinstance(r, dict) and r.get("airway_bill_no")]
        return {"total": len(awbs), "awbs": awbs, "message": None}

    async def cancel_orders(self, awb_numbers: List[str]) -> Dict[str, Any]:
        payload = await self.repository.cancel(join_awbs(awb_numbers))
        results = parse_results(payload.get("data"))
        # iThink numbers the rows "1", "2" … in the order the AWBs were sent.
        for row in results:
            if row["key"].isdigit() and 1 <= int(row["key"]) <= len(awb_numbers):
                row["key"] = awb_numbers[int(row["key"]) - 1]
        ok = sum(r["success"] for r in results)
        return {
            "success": ok == len(results) and ok > 0,
            "message": f"{ok} of {len(awb_numbers)} order(s) cancelled",
            "results": results,
        }

    async def update_payment(self, awb_number: str) -> Dict[str, Any]:
        payload = await self.repository.update_payment(awb_number)
        return {"success": True, "message": to_str(payload.get("html_message")) or "Order payment updated"}

    async def track(self, awb_numbers: List[str]) -> Dict[str, Any]:
        payload = await self.repository.track(join_awbs(awb_numbers))
        data = payload.get("data")
        shipments = [_format_tracking(str(k), v) for k, v in data.items() if isinstance(v, dict)] if isinstance(data, dict) else []
        return {"total": len(shipments), "shipments": shipments}


ithink_orders_service = IThinkOrdersService()
