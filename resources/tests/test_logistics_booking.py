import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from fastapi import HTTPException
from src.main import app
from src.ithink_app.ithink_client import IThinkAPIError
from src.logistics_app.controller import logistics_controller
from src.logistics_app.providers.ithink_provider import IThinkProvider
from src.logistics_app.providers.shiprocket_provider import ShiprocketProvider
from src.logistics_app.schemas import BookShipmentRequest
from src.logistics_app.services import LogisticsService
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError

URL = "/api/v1/logistics/shipments"

BODY = {
    "provider": "shiprocket",
    "courier_id": "10",
    "order_number": "SCZ-1001",
    "order_date": "2026-10-29",
    "pickup": {"postcode": "500001", "shiprocket_location": "Primary", "ithink_warehouse_id": 94},
    "customer": {"name": "Ananya Rao", "phone": "9876543210", "email": "ananya.rao@gmail.com", "address": "Flat 402, Lake View Apartments",
                 "city": "Bengaluru", "state": "Karnataka", "pincode": "560038"},
    "items": [{"name": "Silk Saree - Maroon", "quantity": 2, "price": 1, "hsn_code": "5007"}],
    "payment": "cod",
    "weight": 0.5, "length": 30, "breadth": 25, "height": 5,
    "shipping_charges": 10, "discount": 1,
}


class FakeShiprocketOrders:
    def __init__(self, error=None):
        self.requests, self.error = [], error

    async def create_order(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return {"order_id": 16178831, "shipment_id": 16090281, "channel_order_id": request.channel_order_id}


class FakeShiprocketCourier:
    def __init__(self, assigned=True):
        self.calls, self.assigned = [], assigned

    async def assign_awb(self, shipment_id, courier_id=None):
        self.calls.append((shipment_id, courier_id))
        if self.assigned:
            return {"assigned": True, "awb_code": "141123221084922", "courier_name": "Delhivery Surface",
                    "pickup_scheduled_date": "2026-10-30 10:00:00", "message": "AWB 141123221084922 assigned"}
        return {"assigned": False, "awb_code": None, "message": "Wallet balance is insufficient"}


class FakeIThinkOrders:
    def __init__(self, error=None):
        self.requests, self.error = [], error

    async def create_order(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return {"success": True, "order_number": request.order_number, "awb": "1369010531020", "courier": "delhivery",
                "tracking_url": "https://ithinklogistics.co.in/postship/tracking/1369010531020", "message": "Order booked. AWB 1369010531020"}


class FakeFollowUp:
    """Stands in for partners.after_booking (Shiprocket pickup request + label): nothing real is called."""

    def __init__(self, answer=None, delay=0.0):
        self.calls, self.delay = [], delay
        self.answer = answer or {"label_url": "https://labels.example/label.pdf", "problem": None,
                                 "pickup_requested": True, "pickup_scheduled_date": None}

    async def __call__(self, provider, booking):
        self.calls.append((provider, booking.get("shipment_id"), booking.get("awb")))
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.answer


def use(sr_orders=None, sr_courier=None, it_orders=None, follow_up=None):
    sr_orders, sr_courier, it_orders = sr_orders or FakeShiprocketOrders(), sr_courier or FakeShiprocketCourier(), it_orders or FakeIThinkOrders()
    providers = {
        "shiprocket": ShiprocketProvider(service=object(), orders=sr_orders, courier=sr_courier),
        "ithink": IThinkProvider(http=object(), orders=it_orders),
    }
    logistics_controller.service = LogisticsService(providers)
    logistics_controller.follow_up = follow_up or FakeFollowUp()
    return sr_orders, sr_courier, it_orders


async def run_tests():
    real, real_follow_up = logistics_controller.service, logistics_controller.follow_up
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            print("=== TEST 1: Shiprocket = create order, then assign AWB with the chosen courier ===")
            follow_up = FakeFollowUp()
            sr_orders, sr_courier, it_orders = use(follow_up=follow_up)
            r = await client.post(URL, json=BODY)
            body = r.json()
            print(f"Status: {r.status_code}, booked: {body['booked']}, awb: {body['awb']}")
            assert r.status_code == 200 and body["booked"] is True and body["awb"] == "141123221084922"
            assert body["provider_order_id"] == "16178831" and body["shipment_id"] == "16090281"
            assert sr_courier.calls == [(16090281, 10)] and it_orders.requests == []
            # Then the pickup is requested and the label fetched, in the same answer.
            assert follow_up.calls == [("shiprocket", "16090281", "141123221084922")]
            assert body["label_url"] == "https://labels.example/label.pdf" and body["pickup_requested"] is True
            assert body["follow_up_problem"] is None
            order = sr_orders.requests[0]
            assert order.pickup_location == "Primary" and order.payment_method == "COD"
            assert order.billing.first_name == "Ananya" and order.billing.last_name == "Rao"
            assert order.items[0].units == 2 and order.items[0].hsn == "5007"

            print("\n=== TEST 2: Shiprocket refuses the AWB -> booked false, order kept ===")
            use(sr_courier=FakeShiprocketCourier(assigned=False))
            r = await client.post(URL, json=BODY)
            body = r.json()
            print(f"Status: {r.status_code}, message: {body['message']}")
            assert r.status_code == 200 and body["booked"] is False and "Wallet balance is insufficient" in body["message"]
            assert body["provider_order_id"] == "16178831"

            print("\n=== TEST 2b: the courier step fails with an error -> the caller learns which order was left behind ===")

            class RefusingCourier(FakeShiprocketCourier):
                async def assign_awb(self, shipment_id, courier_id=None):
                    raise ShiprocketAPIError(422, "Courier not available")
            use(sr_courier=RefusingCourier())
            assert (await client.post(URL, json=BODY)).status_code == 422  # this endpoint answers as before
            try:
                await logistics_controller.service.book(BookShipmentRequest(**BODY))
            except HTTPException as exc:
                assert exc.left_behind == {"provider_order_id": "16178831", "shipment_id": "16090281"}
            else:
                raise AssertionError("the refusal was lost")
            print("OK")

            print("\n=== TEST 3: Shiprocket order error -> HTTP error, no AWB call ===")
            _, sr_courier, _ = use(sr_orders=FakeShiprocketOrders(ShiprocketAPIError(422, "Order Id already exists")))
            r = await client.post(URL, json=BODY)
            print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
            assert r.status_code == 422 and sr_courier.calls == []

            print("\n=== TEST 4: iThink = create order with courier + service from courier_id ===")
            _, _, it_orders = use()
            r = await client.post(URL, json={**BODY, "provider": "ithink", "courier_id": "delhivery:surface"})
            body = r.json()
            print(f"Status: {r.status_code}, booked: {body['booked']}, awb: {body['awb']}")
            assert r.status_code == 200 and body["booked"] is True and body["tracking_url"].endswith("1369010531020")
            req = it_orders.requests[0]
            assert req.courier == "delhivery" and req.service_type == "surface" and req.pickup_address_id == 94
            assert req.total_amount == 11 and req.payment_mode == "cod" and req.width == 25 and req.products[0].hsn_code == "5007"

            print("\n=== TEST 5: iThink error -> 400 with iThink's message ===")
            use(it_orders=FakeIThinkOrders(IThinkAPIError(400, "Pincode not serviceable")))
            r = await client.post(URL, json={**BODY, "provider": "ithink", "courier_id": "maruti:surface"})
            print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
            assert r.status_code == 400 and r.json()["detail"]["message"] == "Pincode not serviceable"

            print("\n=== TEST 6: validation before calling anyone ===")
            sr_orders, sr_courier, it_orders = use()
            no_wh = {**BODY, "provider": "ithink", "pickup": {"postcode": "500001", "shiprocket_location": "Primary"}}
            r = await client.post(URL, json=no_wh)
            assert r.status_code == 422 and "ithink_warehouse_id" in r.text
            no_loc = {**BODY, "pickup": {"postcode": "500001", "ithink_warehouse_id": 94}}
            r = await client.post(URL, json=no_loc)
            assert r.status_code == 422 and "shiprocket_location" in r.text
            no_hsn = {**BODY, "items": [{"name": "Saree", "quantity": 1, "price": 1}]}
            r = await client.post(URL, json=no_hsn)
            assert r.status_code == 422
            r = await client.post(URL, json={**BODY, "items": [{"name": "Saree", "quantity": 1, "price": 2, "hsn_code": "5007"}]})
            assert r.status_code == 422  # ₹1 item price limit
            r = await client.post(URL, json={**BODY, "provider": "delhivery"})
            assert r.status_code == 400 and "Unknown provider" in r.json()["detail"]
            assert sr_orders.requests == [] and it_orders.requests == []
            print("OK: missing warehouse / location / HSN -> 422, unknown provider -> 400, nothing sent")

            print("\n=== TEST 7: not booked -> no pickup request, no label ===")
            follow_up = FakeFollowUp()
            use(sr_courier=FakeShiprocketCourier(assigned=False), follow_up=follow_up)
            r = await client.post(URL, json=BODY)
            assert r.status_code == 200 and r.json()["booked"] is False and follow_up.calls == []
            print("OK")

            print("\n=== TEST 8: pickup refused -> booking stands, problem says to ask again ===")
            use(follow_up=FakeFollowUp({"label_url": None, "problem": None, "pickup_requested": False,
                                        "pickup_scheduled_date": None}))
            r = await client.post(URL, json=BODY)
            body = r.json()
            assert r.status_code == 200 and body["booked"] is True and body["pickup_requested"] is False
            assert "ask for it again" in body["follow_up_problem"]
            print(f"OK: {body['follow_up_problem']}")

            print("\n=== TEST 9: follow-up too slow -> booking still answered ===")
            from src.logistics_app import controller as logistics_controller_module
            saved = logistics_controller_module.AFTER_BOOKING_TIMEOUT_SECONDS
            logistics_controller_module.AFTER_BOOKING_TIMEOUT_SECONDS = 0.05
            try:
                use(follow_up=FakeFollowUp(delay=1))
                r = await client.post(URL, json=BODY)
            finally:
                logistics_controller_module.AFTER_BOOKING_TIMEOUT_SECONDS = saved
            body = r.json()
            assert r.status_code == 200 and body["booked"] is True and body["awb"] == "141123221084922"
            assert body["pickup_requested"] is False and "took too long" in body["follow_up_problem"]
            print(f"OK: {body['follow_up_problem']}")

            print("\n=== TEST 10: iThink booking -> label fetched, no Shiprocket pickup ===")
            follow_up = FakeFollowUp({"label_url": "https://ithink.example/label.pdf", "problem": None,
                                      "pickup_requested": None, "pickup_scheduled_date": None})
            use(follow_up=follow_up)
            r = await client.post(URL, json={**BODY, "provider": "ithink", "courier_id": "delhivery:surface"})
            body = r.json()
            assert r.status_code == 200 and follow_up.calls[0][0] == "ithink"
            assert body["label_url"] == "https://ithink.example/label.pdf" and body["pickup_requested"] is None
            print("OK")
    finally:
        logistics_controller.service = real
        logistics_controller.follow_up = real_follow_up

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
