from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_courier_app.services import ShiprocketCourierService, shiprocket_courier_service
from src.shiprocket_app.shiprocket_orders_app.schemas import CustomerAddress, OrderItem, OrderRequest
from src.shiprocket_app.shiprocket_orders_app.services import ShiprocketOrdersService, shiprocket_orders_service
from src.shiprocket_app.shiprocket_serviceability_app.schemas import ServiceabilityQuery
from src.shiprocket_app.shiprocket_serviceability_app.services import (
    ShiprocketServiceabilityService,
    shiprocket_serviceability_service,
)
from src.logistics_app.schemas import BookShipmentRequest, Quote, QuoteQuery


def _to_quote(courier: Dict[str, Any]) -> Quote:
    return Quote(
        provider="shiprocket",
        courier_id=str(courier["courier_company_id"]),
        courier_name=courier["courier_name"],
        rate=courier.get("rate"),
        freight_charge=courier.get("freight_charge"),
        cod_charges=courier.get("cod_charges"),
        rto_charges=courier.get("rto_charges"),
        estimated_delivery_days=courier.get("estimated_delivery_days"),
        etd=courier.get("etd"),
        mode=courier.get("mode"),
        cod_available=courier.get("cod_available"),
        rating=courier.get("rating"),
        recommended=courier.get("is_recommended", False),
    )


def build_order_request(request: BookShipmentRequest) -> OrderRequest:
    first, _, last = request.customer.name.strip().partition(" ")
    c = request.customer
    return OrderRequest(
        channel_order_id=request.order_number,
        order_date=request.order_date,
        pickup_location=request.pickup.shiprocket_location,
        billing=CustomerAddress(
            first_name=first, last_name=last or None, address=c.address, address_2=c.address_2, city=c.city,
            state=c.state, country=c.country, pincode=c.pincode, email=c.email, phone=c.phone,
        ),
        items=[OrderItem(name=i.name, sku=i.sku, units=i.quantity, selling_price=i.price, hsn=i.hsn_code) for i in request.items],
        payment_method="COD" if request.payment == "cod" else "Prepaid",
        shipping_charges=request.shipping_charges,
        total_discount=request.discount,
        length=request.length,
        breadth=request.breadth,
        height=request.height,
        weight=request.weight,
        reseller_name=request.reseller_name,
    )


class ShiprocketProvider:
    """Connector: quotes from Shiprocket serviceability; booking = create order (free) + assign AWB (charged)."""

    code = "shiprocket"

    def __init__(
        self,
        service: Optional[ShiprocketServiceabilityService] = None,
        orders: Optional[ShiprocketOrdersService] = None,
        courier: Optional[ShiprocketCourierService] = None,
    ):
        self.service = service or shiprocket_serviceability_service
        self.orders = orders or shiprocket_orders_service
        self.courier = courier or shiprocket_courier_service

    async def quote(self, query: QuoteQuery) -> List[Quote]:
        result = await self.service.check_serviceability(ServiceabilityQuery(**query.model_dump(exclude_none=True)))
        return [_to_quote(c) for c in result["couriers"]]

    async def book(self, request: BookShipmentRequest) -> Dict[str, Any]:
        created = await call_shiprocket(self.orders.create_order(build_order_request(request)))
        base = {
            "provider": self.code,
            "order_number": request.order_number,
            "courier_id": request.courier_id,
            "provider_order_id": str(created["order_id"]) if created.get("order_id") else None,
            "shipment_id": str(created["shipment_id"]) if created.get("shipment_id") else None,
        }
        if not created.get("shipment_id"):
            return {**base, "booked": False, "message": "Order created in Shiprocket, but it returned no shipment to book"}
        # The order exists from here on; if the courier booking fails it stays as a NEW order in Shiprocket.
        try:
            assigned = await call_shiprocket(self.courier.assign_awb(created["shipment_id"], int(request.courier_id)))
        except HTTPException as exc:
            # The caller must know the order is there, to cancel it before booking elsewhere.
            exc.left_behind = {"provider_order_id": base["provider_order_id"], "shipment_id": base["shipment_id"]}
            raise
        return {
            **base,
            "booked": assigned["assigned"],
            "courier_name": assigned.get("courier_name"),
            "awb": assigned.get("awb_code"),
            "pickup_scheduled_date": assigned.get("pickup_scheduled_date"),
            "tracking_url": f"https://shiprocket.co/tracking/{assigned['awb_code']}" if assigned.get("awb_code") else None,
            "message": assigned["message"] if assigned["assigned"]
            else f"Order created in Shiprocket (#{created['order_id']}), but the courier was not booked: {assigned['message']}",
        }
