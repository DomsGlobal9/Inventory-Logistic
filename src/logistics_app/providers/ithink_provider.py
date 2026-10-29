from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_client import IThinkAPIError, IThinkHttpClient, ithink_http
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_orders_app.schemas import CreateOrderRequest, OrderAddress, OrderItem
from src.ithink_app.ithink_orders_app.services import IThinkOrdersService, ithink_orders_service
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str
from src.logistics_app.schemas import BookShipmentRequest, Quote, QuoteQuery

# iThink requires product_mrp > 0. Used only when the caller sends no declared_value (COD fees may then be understated).
FALLBACK_PRODUCT_MRP = 1


def _yes(value: Any) -> bool:
    return str(value or "").strip().upper() == "Y"


def _num(value: Optional[float]) -> Optional[str]:
    return None if value is None else f"{value:g}"


def build_rate_request(query: QuoteQuery) -> Dict[str, Any]:
    data = {
        "from_pincode": query.pickup_postcode,
        "to_pincode": query.delivery_postcode,
        "shipping_weight_kg": _num(query.weight),
        "shipping_length_cms": _num(query.length),
        "shipping_width_cms": _num(query.breadth),
        "shipping_height_cms": _num(query.height),
        "order_type": "forward",
        "payment_method": "cod" if query.cod else "prepaid",
        "product_mrp": _num(query.declared_value) if query.declared_value else str(FALLBACK_PRODUCT_MRP),
    }
    return {k: v for k, v in data.items() if v is not None}


def _to_quote(row: Dict[str, Any], expected_date: Optional[str]) -> Quote:
    name = to_str(row.get("logistic_name")) or "Unknown"
    service = to_str(row.get("service_type"))
    return Quote(
        provider="ithink",
        # iThink books by courier name + service type ("logistics" + "s_type" in order/add).
        courier_id=f"{name.lower()}:{(service or '').lower()}",
        courier_name=f"{name} {service}" if service else name,
        rate=to_float(row.get("rate")),
        freight_charge=to_float(row.get("freight_charges")),
        cod_charges=to_float(row.get("cod_charges")),
        estimated_delivery_days=to_int(row.get("delivery_tat")),
        etd=expected_date,
        mode=service,
        cod_available=_yes(row.get("cod")),
        rating=None,
        recommended=False,
    )


def build_create_request(request: BookShipmentRequest) -> CreateOrderRequest:
    # courier_id from our quotes is "<logistics name>:<service type>", e.g. "delhivery:surface".
    courier, _, service = request.courier_id.partition(":")
    c = request.customer
    return CreateOrderRequest(
        order_number=request.order_number,
        order_date=request.order_date,
        total_amount=max(request.total, 1),
        customer=OrderAddress(
            name=c.name, address=c.address, address_2=c.address_2, pincode=c.pincode, city=c.city,
            state=c.state, country=c.country, phone=c.phone, email=c.email,
        ),
        products=[OrderItem(name=i.name, sku=i.sku, quantity=i.quantity, price=i.price, hsn_code=i.hsn_code) for i in request.items],
        length=request.length,
        width=request.breadth,
        height=request.height,
        weight=request.weight,
        payment_mode=request.payment,
        shipping_charges=request.shipping_charges,
        total_discount=request.discount,
        reseller_name=request.reseller_name,
        pickup_address_id=request.pickup.ithink_warehouse_id,
        courier=courier or None,
        service_type=service if service in ("air", "surface") else None,
    )


class IThinkProvider:
    """Connector for iThink Logistics: quotes from the Get Rate API; booking with Create order (books the AWB, charged)."""

    code = "ithink"

    def __init__(self, http: Optional[IThinkHttpClient] = None, orders: Optional[IThinkOrdersService] = None):
        self.http = http or ithink_http
        self.orders = orders or ithink_orders_service

    async def quote(self, query: QuoteQuery) -> List[Quote]:
        try:
            payload = await self.http.post(IThinkEndpoints.RATE_CHECK, build_rate_request(query))
        except IThinkAPIError as exc:
            # "The Pincode 999999 is not serviceable." is a valid answer (no couriers), not a provider failure.
            if "not serviceable" in exc.message.lower():
                return []
            raise

        edd = payload.get("edd_date") if isinstance(payload.get("edd_date"), dict) else {}
        expected = to_str(edd.get("max_edd")) or to_str(payload.get("expected_delivery_date"))
        payment_flag = "cod" if query.cod else "prepaid"
        quotes = []
        for row in payload.get("data") or []:
            if not isinstance(row, dict):
                continue
            # Skip couriers that can't take this payment type or can't pick up from the boutique's PIN.
            if not (_yes(row.get(payment_flag)) and _yes(row.get("pickup"))):
                continue
            quote = _to_quote(row, expected)
            if query.mode and (quote.mode or "").lower() != query.mode.lower():
                continue
            quotes.append(quote)
        return quotes

    async def book(self, request: BookShipmentRequest) -> Dict[str, Any]:
        created = await call_ithink(self.orders.create_order(build_create_request(request)))
        return {
            "booked": bool(created.get("awb")),
            "provider": self.code,
            "order_number": created.get("order_number") or request.order_number,
            "courier_id": request.courier_id,
            "courier_name": created.get("courier"),
            "awb": created.get("awb"),
            "tracking_url": created.get("tracking_url"),
            "message": created["message"],
        }
