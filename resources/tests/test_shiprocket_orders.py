import asyncio
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_orders_app.controller import shiprocket_orders_controller
from src.shiprocket_app.shiprocket_orders_app.services import ShiprocketOrdersService

URL = "/api/v1/shiprocket/orders"

ORDER = {
    "channel_order_id": "SCZ-TEST-1",
    "order_date": "2026-10-28T10:30:00",
    "pickup_location": "Primary",
    "billing": {
        "first_name": "Ananya", "last_name": "Rao", "address": "Flat 402, Lake View Apartments",
        "city": "Bengaluru", "state": "Karnataka", "pincode": "560038",
        "email": "ananya@example.com", "phone": "9876543210",
    },
    "items": [
        {"name": "Silk Saree - Maroon", "sku": "SAR-MAR-001", "units": 2, "selling_price": 1},
        {"name": "Blouse", "sku": "BLS-001", "units": 1, "selling_price": 0.5, "tax": 5},
    ],
    "payment_method": "Prepaid",
    "total_discount": 0.25,
    "length": 30, "breadth": 25, "height": 5, "weight": 0.8,
    "reseller_name": "Jyoti Atelier",
}

LIST_RESPONSE = {
    "data": [{
        "id": 16178831, "channel_order_id": "224-4779888", "customer_name": "Majin Bu",
        "customer_email": "a@b.com", "customer_phone": "9988998899", "pickup_location": "Primary",
        "total": "9000.00", "status": "NEW", "status_code": 1, "payment_method": "prepaid",
        "created_at": "31 Jul 2019, 03:03 PM",
        "products": [{"name": "Kunai", "channel_sku": "chakra123", "quantity": 10}],
        "shipments": [{"id": 16028538, "awb": "", "courier": "", "weight": 0, "dimensions": "0.00x0.00x0.00", "etd": "NA"}],
    }],
    "meta": {"pagination": {"total": 41, "count": 1, "per_page": 1, "current_page": 3, "total_pages": 41}},
}

DETAIL_RESPONSE = {
    "data": {
        "id": 259492257, "channel_order_id": "1873081902", "customer_name": "DemoHome", "customer_phone": "9876543236",
        "customer_address": "408, Gautami, Kondapur", "customer_city": "North West Delhi", "customer_state": "Delhi",
        "customer_pincode": "110088", "customer_country": "India", "total": 345, "net_total": "345.00",
        "status": "NEW", "status_code": 1, "payment_method": "prepaid", "order_date": "21 Sep 2022",
        "products": [{"name": "Kurti", "sku": "K-1", "quantity": 1, "selling_price": "345.00"}],
        "shipments": {"id": 1, "awb": None, "courier": None},
        "pickup_location": "Plot No 1, Road No 1, Hyderabad, Telangana, 500001",
        "pickup_address": {"id": 71331013, "pickup_code": "Primary", "pin_code": "500001"},
    }
}


class FakeRepository:
    def __init__(self):
        self.calls = []
        self.errors = {}
        self.invalid_order_ids = set()
        self.list_pages = None  # optional {page_number: response} for multi-page list tests

    async def _record(self, name, *args, response=None):
        self.calls.append((name, args))
        if name in self.errors:
            raise self.errors[name]
        return response

    async def create_order(self, payload):
        return await self._record("create", payload, response={"order_id": 16161616, "shipment_id": 15151515, "status": "NEW", "status_code": 1, "awb_code": None})

    async def update_order(self, payload):
        return await self._record("update", payload, response={"success": True, "partially_update": True, "not_updated_fields": "order_date ,pickup_location ,billing_city"})

    async def cancel_orders(self, order_ids):
        return await self._record("cancel", order_ids)

    async def change_pickup_location(self, order_ids, pickup_location):
        return await self._record("pickup", order_ids, pickup_location, response={"message": "Pickup location Updated"})

    async def update_delivery_address(self, payload):
        if payload["order_id"] in self.invalid_order_ids:
            self.calls.append(("address", (payload,)))
            raise ShiprocketAPIError(422, "Oops! Invalid Data.", {"errors": {"order_id": ["The selected order id is invalid."]}})
        return await self._record("address", payload)

    async def list_orders(self, params):
        response = self.list_pages[params.get("page", 1)] if self.list_pages else LIST_RESPONSE
        return await self._record("list", params, response=response)

    async def get_order(self, order_id):
        return await self._record("get", order_id, response=DETAIL_RESPONSE)

    async def export_orders(self):
        return await self._record("export", response={"status": 200, "is_background_downloading": 1})


def use_fake() -> FakeRepository:
    repo = FakeRepository()
    shiprocket_orders_controller.service = ShiprocketOrdersService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real_service = shiprocket_orders_controller.service
    try:
        print("=== TEST 1: create order -> Shiprocket payload ===")
        repo = use_fake()
        r = await client.post(URL, json=ORDER)
        body = r.json()
        sent = repo.calls[0][1][0]
        print(f"Status: {r.status_code}, order_id: {body['order_id']}, sub_total: {body['sub_total']}")
        assert r.status_code == 201 and body["order_id"] == 16161616 and body["shipment_id"] == 15151515
        assert sent["order_id"] == "SCZ-TEST-1" and sent["order_date"] == "2026-10-28 10:30"
        assert sent["sub_total"] == 2 * 1 + 0.5 - 0.25 == body["sub_total"]
        assert sent["shipping_is_billing"] is True and "shipping_address" not in sent
        assert sent["billing_customer_name"] == "Ananya" and sent["billing_pincode"] == "560038"
        assert sent["order_items"][1] == {"name": "Blouse", "sku": "BLS-001", "units": 1, "selling_price": 0.5, "tax": 5}
        assert sent["reseller_name"] == "Jyoti Atelier" and "invoice_number" not in sent

        print("\n=== TEST 2: separate shipping address + explicit sub_total ===")
        repo = use_fake()
        shipping = {**ORDER["billing"], "first_name": "Meera", "email": None, "pincode": "500019"}
        r = await client.post(URL, json={**ORDER, "shipping": shipping, "sub_total": 5000})
        sent = repo.calls[0][1][0]
        print(f"Status: {r.status_code}, shipping_is_billing: {sent['shipping_is_billing']}, shipping_pincode: {sent['shipping_pincode']}")
        assert r.status_code == 201 and sent["shipping_is_billing"] is False
        assert sent["shipping_customer_name"] == "Meera" and "shipping_email" not in sent and sent["sub_total"] == 5000

        print("\n=== TEST 3: invalid order rejected before calling Shiprocket ===")
        repo = use_fake()
        bad = {**ORDER, "items": [], "billing": {**ORDER["billing"], "phone": "123", "email": None}, "length": 0.2}
        r = await client.post(URL, json=bad)
        fields = sorted({".".join(map(str, e["loc"][1:])) for e in r.json()["detail"]})
        print(f"Status: {r.status_code}, fields: {fields}")
        assert r.status_code == 422 and repo.calls == []
        assert {"items", "billing.phone", "length"} <= set(fields)
        r = await client.post(URL, json={**ORDER, "billing": {**ORDER["billing"], "email": None}})
        print(f"Missing billing email -> {r.status_code}: {r.json()['detail'][0]['msg']}")
        assert r.status_code == 422

        print("\n=== TEST 4: Shiprocket 422 (e.g. duplicate order id) passed through ===")
        repo = use_fake()
        repo.errors["create"] = ShiprocketAPIError(422, "Oops! Invalid Data.", {"errors": {"order_id": ["The order id has already been taken."]}})
        r = await client.post(URL, json=ORDER)
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 422 and "order_id" in r.json()["detail"]["errors"]

        print("\n=== TEST 5: update order (partial update reported) ===")
        repo = use_fake()
        r = await client.put(URL, json=ORDER)
        body = r.json()
        print(f"Status: {r.status_code}, partially_updated: {body['partially_updated']}, not_updated: {body['not_updated_fields']}")
        assert r.status_code == 200 and body["partially_updated"] is True
        assert body["not_updated_fields"] == ["order_date", "pickup_location", "billing_city"]

        print("\n=== TEST 6: cancel / change pickup / delivery address / export ===")
        repo = use_fake()
        r1 = await client.post(f"{URL}/cancel", json={"order_ids": [11, 12]})
        r2 = await client.patch(f"{URL}/pickup-location", json={"order_ids": [11], "pickup_location": "Jyoti Atelier"})
        r3 = await client.patch(f"{URL}/11/delivery-address", json={
            "customer_name": "Ananya Rao", "phone": "9876543210", "address": "New Flat 7", "city": "Bengaluru",
            "state": "Karnataka", "pincode": "560001"})
        r4 = await client.post(f"{URL}/export")
        print(f"Statuses: {[r1.status_code, r2.status_code, r3.status_code, r4.status_code]}")
        print(f"Messages: {[r.json()['message'] for r in (r1, r2, r3, r4)]}")
        assert [r.status_code for r in (r1, r2, r3, r4)] == [200] * 4
        assert repo.calls[0] == ("cancel", ([11, 12],))
        assert repo.calls[1] == ("pickup", ([11], "Jyoti Atelier"))
        address = repo.calls[2][1][0]
        assert address["order_id"] == 11 and address["shipping_pincode"] == "560001" and address["shipping_country"] == "India"
        assert "shipping_email" not in address and repo.calls[3][0] == "export"
        r = await client.post(f"{URL}/cancel", json={"order_ids": []})
        assert r.status_code == 422

        print("\n=== TEST 7: list orders (query mapping + formatting) ===")
        repo = use_fake()
        r = await client.get(URL, params={"page": 3, "per_page": 1, "from_date": "2026-10-01", "to_date": "2026-10-28",
                                          "filter_by": "status", "filter": "NEW", "search": "SCZ"})
        body = r.json()
        params = repo.calls[0][1][0]
        print(f"Status: {r.status_code}, sent: {params}")
        print(f"Pagination: {body['pagination']}, first: {body['orders'][0]['channel_order_id']} total={body['orders'][0]['total']}")
        assert r.status_code == 200 and params["from"] == "2026-10-01" and params["to"] == "2026-10-28"
        assert "from_date" not in params and params["page"] == 3 and params["filter"] == "NEW"
        order = body["orders"][0]
        assert order["total"] == 9000.0 and order["products"][0]["sku"] == "chakra123" and order["shipments"][0]["awb"] is None
        assert body["pagination"]["total_pages"] == 41 and body["pagination"]["has_next"] is True  # page 3 of 41

        print("\n=== TEST 8: order details (shipments as object) and not-found ===")
        repo = use_fake()
        r = await client.get(f"{URL}/259492257")
        body = r.json()
        print(f"Status: {r.status_code}, customer: {body['customer_name']}, city: {body['customer_city']}, shipments: {len(body['shipments'])}")
        assert r.status_code == 200 and body["net_total"] == 345.0 and len(body["shipments"]) == 1
        assert body["pickup_location"] == "Primary"  # name, not the address text
        assert body["products"][0]["selling_price"] == 345.0
        repo.errors["get"] = ShiprocketAPIError(400, "Order ID not found")
        r = await client.get(f"{URL}/1")
        print(f"Unknown order -> {r.status_code}: {r.json()['detail']}")
        assert r.status_code == 404

        print("\n=== TEST 9: SKU auto-generated from the name when empty ===")
        repo = use_fake()
        items = [
            {"name": "Silk Saree - Maroon", "units": 1, "selling_price": 1},
            {"name": "Silk Saree - Maroon", "sku": "", "units": 1, "selling_price": 1},
            {"name": "Café Kurti (Size M)", "sku": "  ", "units": 1, "selling_price": 1},
            {"name": "साड़ी", "units": 1, "selling_price": 1},
            {"name": "Blouse", "sku": "BLS-001", "units": 1, "selling_price": 1},
        ]
        r = await client.post(URL, json={**ORDER, "items": items})
        skus = [i["sku"] for i in repo.calls[0][1][0]["order_items"]]
        print(f"Status: {r.status_code}, SKUs sent: {skus}")
        assert r.status_code == 201
        assert skus == ["SILK-SAREE-MAROON", "SILK-SAREE-MAROON-2", "CAFE-KURTI-SIZE-M", "ITEM-4", "BLS-001"]

        print("\n=== TEST 9b: item price above the Rs 1 limit -> 422, nothing sent ===")
        repo = use_fake()
        r = await client.post(URL, json={**ORDER, "items": [{"name": "Saree", "units": 1, "selling_price": 1.01}]})
        assert r.status_code == 422 and repo.calls == [] and "less than or equal to 1" in r.text

        print("\n=== TEST 10: same delivery address for several orders ===")
        address = {"customer_name": "Ananya Rao", "phone": "9876543210", "address": "Flat 7, MG Road",
                   "city": "Bengaluru", "state": "Karnataka", "pincode": "560001"}
        repo = use_fake()
        r = await client.patch(f"{URL}/delivery-address", json={"order_ids": [101, 102, 101], "address": address})
        body = r.json()
        sent = sorted(c[1][0]["order_id"] for c in repo.calls)
        print(f"All OK -> {r.status_code}: {body}, Shiprocket calls for: {sent}")
        assert r.status_code == 200 and body["success"] is True and body["updated"] == [101, 102] and body["failed"] == []
        assert sent == [101, 102] and all(c[1][0]["shipping_pincode"] == "560001" for c in repo.calls)

        repo = use_fake()
        repo.invalid_order_ids = {102}
        r = await client.patch(f"{URL}/delivery-address", json={"order_ids": [101, 102], "address": address})
        body = r.json()
        print(f"Partial -> {r.status_code}: {body}")
        assert r.status_code == 200 and body["success"] is False and body["updated"] == [101]
        assert body["failed"] == [{"order_id": 102, "message": "order_id: The selected order id is invalid."}]

        repo = use_fake()
        repo.invalid_order_ids = {101, 102}
        r = await client.patch(f"{URL}/delivery-address", json={"order_ids": [101, 102], "address": address})
        print(f"All failed -> {r.status_code}: {r.json()['detail']}")
        assert r.status_code == 422

        r = await client.patch(f"{URL}/delivery-address", json={"order_ids": [], "address": address})
        r2 = await client.patch(f"{URL}/delivery-address", json={"order_ids": [101], "address": {**address, "pincode": "12"}})
        print(f"Empty list -> {r.status_code}, bad PIN -> {r2.status_code}")
        assert r.status_code == 422 and r2.status_code == 422

        print("\n=== TEST 11: status tabs (grouping across Shiprocket pages + local paging) ===")
        statuses = ["NEW", "CANCELED", "Cancelled", "ON HOLD", "DELIVERED", "RTO_IN_TRANSIT", "NEW", "IN TRANSIT",
                    "OUT FOR DELIVERY", "RETURN PENDING", "READY TO SHIP", "PICKUP SCHEDULED", "NEW"]
        rows = [{"id": i + 1, "channel_order_id": f"SCZ-{i + 1}", "status": s} for i, s in enumerate(statuses)]
        repo = use_fake()
        repo.list_pages = {
            1: {"data": rows[:7], "meta": {"pagination": {"total": 13, "total_pages": 2}}},
            2: {"data": rows[7:], "meta": {"pagination": {"total": 13, "total_pages": 2}}},
        }
        expected = {"new": [1, 7, 13], "cancelled": [2, 3], "on_hold": [4], "delivered": [5], "rto": [6],
                    "in_transit": [8, 9], "returns": [10], "ready_to_ship": [11], "pickup_scheduled": [12]}
        for tab, ids in expected.items():
            r = await client.get(URL, params={"status": tab})
            got = [o["id"] for o in r.json()["orders"]]
            assert r.status_code == 200 and got == ids, (tab, got)
        sent = repo.calls[0][1][0]
        assert sent["per_page"] == 100 and "status" not in sent and len(repo.calls) == 2 * len(expected)
        r = await client.get(URL, params={"status": "new", "per_page": 2, "page": 2})
        body = r.json()
        print(f"Tabs OK: {list(expected)}; 'new' page 2 of size 2 -> {[o['id'] for o in body['orders']]}, {body['pagination']}")
        assert [o["id"] for o in body["orders"]] == [13]
        assert body["pagination"] == {"total": 3, "count": 1, "per_page": 2, "current_page": 2, "total_pages": 2,
                                      "has_next": False, "total_known": True}
        r = await client.get(URL, params={"status": "lost"})
        assert r.status_code == 422
    finally:
        shiprocket_orders_controller.service = real_service


async def run_live_read_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    r = await client.get(URL, params={"per_page": 5})
    body = r.json()
    print(f"=== LIVE 1: list orders -> {r.status_code}")
    if r.status_code != 200:
        print(f"Detail: {body.get('detail')}")
    assert r.status_code == 200
    print(f"Total orders: {body['pagination']['total']}")
    for o in body["orders"]:
        print(f"  - #{o['id']} ({o['channel_order_id']}) {o['status']} · {o['customer_name']} · Rs {o['total']}")

    if body["orders"]:
        order_id = body["orders"][0]["id"]
        r = await client.get(f"{URL}/{order_id}")
        print(f"\n=== LIVE 2: order {order_id} details -> {r.status_code}")
        assert r.status_code == 200
        d = r.json()
        print(f"  {d['customer_name']} · {d['customer_city']} {d['customer_pincode']} · items: {[p['name'] for p in d['products']]}")

    r = await client.get(f"{URL}/1")
    print(f"\n=== LIVE 3: unknown order -> {r.status_code}: {r.json().get('detail')}")
    assert r.status_code == 404


async def run_live_write_tests(client: httpx.AsyncClient):
    """Creates a real (free) order, updates it, and cancels it. Leaves one CANCELED order in the account."""
    print("\n##### LIVE WRITE TESTS (creates and cancels a real order) #####")
    pickups = (await client.get("/api/v1/shiprocket/pickup-locations")).json()["pickup_locations"]
    primary = next((p for p in pickups if p["is_primary_location"]), pickups[0])
    order = {**ORDER, "channel_order_id": f"SCZ-TEST-{int(time.time())}", "order_date": None, "pickup_location": primary["pickup_location"]}

    r = await client.post(URL, json=order)
    print(f"=== CREATE -> {r.status_code}: {r.json()}")
    assert r.status_code == 201
    order_id = r.json()["order_id"]
    try:
        r = await client.put(URL, json={**order, "items": [order["items"][0]]})
        print(f"=== UPDATE -> {r.status_code}: {r.json()}")
        assert r.status_code == 200
        r = await client.patch(f"{URL}/{order_id}/delivery-address", json={
            "customer_name": "Ananya Rao", "phone": "9876543210", "address": "Flat 7, MG Road", "city": "Bengaluru",
            "state": "Karnataka", "pincode": "560001"})
        print(f"=== ADDRESS -> {r.status_code}: {r.json()}")
        assert r.status_code == 200
        d = (await client.get(f"{URL}/{order_id}")).json()
        print(f"=== DETAILS -> {d['status']} · {d['customer_address']} {d['customer_pincode']} · items: {[p['name'] for p in d['products']]}")
    finally:
        r = await client.post(f"{URL}/cancel", json={"order_ids": [order_id]})
        print(f"=== CANCEL -> {r.status_code}: {r.json()}")
    assert r.status_code == 200


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as client:
        await run_offline_tests(client)
        live = "--live" in sys.argv or "--live-write" in sys.argv
        if live and not (settings.USEREMAIL and settings.USERPASSWORD.get_secret_value()):
            print("\nSkipped live tests: USEREMAIL / USERPASSWORD not set in .env")
        elif live:
            await run_live_read_tests(client)
            if "--live-write" in sys.argv:
                await run_live_write_tests(client)
            await client.post("/api/v1/shiprocket/auth/logout")
        else:
            print("\n(Live tests skipped; --live = read-only, --live-write = also create/update/cancel a real order)")

    await shiprocket_http.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
