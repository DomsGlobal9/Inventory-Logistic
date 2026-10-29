import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.config.ithink_config import ITHINK_TRACK_BASE_URL, IThinkEndpoints as E
from src.ithink_app.ithink_client import IThinkAPIError, ithink_http

API = "/api/v1/ithink"

# Canned iThink replies (shapes from the v3 docs and from real responses).
RESPONSES = {
    E.PINCODE_CHECK: {"status": "success", "data": {"560038": {"delhivery": {"prepaid": "Y", "cod": "Y", "pickup": "Y", "district": "BANGALORE"},
                                                               "ekart": {"prepaid": "Y", "cod": "N", "pickup": "N"}}}},
    E.STATES: {"status": "success", "data": [{"id": "36", "state_name": "telangana"}, {"id": "2", "state_name": "andhra pradesh"}]},
    E.CITIES: {"status": "success", "data": [{"id": "4492", "city_name": "Hyderabad", "state_id": "36"}]},
    E.WAREHOUSE_GET: {"status": "success", "data": [{"id": "94", "company_name": "ITL", "mobile": "+91 9876543210", "address1": "104, Shreeji Sharan",
                                                    "pincode": "400067", "city_name": "Mumbai", "state_name": "Maharashtra", "country_name": "India", "status": "approved"}]},
    E.WAREHOUSE_ADD: {"status": "success", "status_code": 200, "html_message": "Warehouse Added Successfully. Awaiting for pending approval.", "warehouse_id": 94},
    E.RATE_ZONE: {"status": "success", "data": {"Delhivery": {"A": "53.28", "B": "61.05"}, "Maruti": {"A": "37.4", "B": []}}},
    E.ORDER_ADD: {"status": "success", "data": {"1": {"status": "Success", "remark": "", "waybill": "1369010531020", "refnum": "SCZ-1001",
                                                     "logistic_name": "delhivery", "tracking_url": "https://ithinklogistics.co.in/postship/tracking/1369010531020"}}},
    E.ORDER_SYNC: {"status_code": 200, "data": {"1": {"status": "Success", "remark": "Oder Processed Successfully", "refnum": "SCZ-1001"}}},
    E.ORDER_DETAILS: {"status": "success", "data": {"4289479049381": {
        "awb_no": "12345678984394", "order": "SCZ-1001", "order_date": "2026-10-10 08:57:27", "total_amount": "2499.00", "customer_name": "Ananya Rao",
        "customer_address1": "Flat 402", "customer_city": "Bengaluru", "customer_state": "Karnataka", "customer_pincode": "560038",
        "products": [{"product_name": "Silk Saree", "product_sku": "SS-1", "product_quantity": "1", "product_price": "2499.00"}],
        "weight": "0.5", "unbilled_fwd_charges": 53.28, "unbilled_total_charges": "62.87", "unbilled_zone": "B", "billed_total_charges": "0.000",
        "logistic": "Delhivery", "latest_courier_status": "In Transit", "payment_mode": "Prepaid", "pickup_address_id": "94"}}},
    E.ORDER_COUNT: {"status": "success", "total_count": 233},
    E.ORDER_AWBS: {"status": "success", "Awb list": [{"airway_bill_no": "7801000000001"}, {"airway_bill_no": "8051000000002"}]},
    E.ORDER_CANCEL: {"status": "success", "data": {"1": {"status": "Success", "remark": "", "refnum": "SCZ-1001"},
                                                  "2": {"status": "Error", "remark": "Already picked up", "refnum": "SCZ-1002"}}},
    E.ORDER_UPDATE_PAYMENT: {"status": "success", "html_message": "Order Payment Updated"},
    E.ORDER_TRACK: {"status_code": 200, "data": {"1369010033902": {
        "message": "success", "awb_no": "1369010033902", "logistic": "Delhivery", "order_type": "forward", "current_status": "In Transit",
        "current_status_code": "UD", "ofd_count": "0", "expected_delivery_date": "2026-11-02",
        "last_scan_details": {"status": "In Transit", "status_code": "UD", "status_date_time": "2026-10-29 18:11:26", "scan_location": "Hyderabad Hub"},
        "order_details": {"order_type": "COD", "order_number": "SCZ-1001"},
        "order_date_time": {"pickup_date": "2026-10-29", "delivery_date": ""},
        "customer_details": {"customer_name": "Ananya Rao", "customer_city": "Bengaluru", "customer_pincode": "560038"},
        "scan_details": [{"status": "Manifested", "scan_date_time": "2026-10-29 14:05:57"}, {"status": "In Transit", "scan_date_time": "2026-10-29 18:11:26"}]}}},
    E.LABEL: {"status": "success", "file_name": "https://my.ithinklogistics.com/uploads/shipping/label.pdf"},
    E.MANIFEST: {"status": "success", "file_name": "https://my.ithinklogistics.com/uploads/shipping/manifest.pdf"},
    E.INVOICE: {"status": "success", "file_name": "https://my.ithinklogistics.com/uploads/shipping/invoice.pdf"},
    E.REMITTANCE: {"status": "success", "data": [{"remittance_id": "1", "remittance_date": "20 Oct 2026", "cod_generated": "1200.00", "cod_remitted": "1150.50"}]},
    E.REMITTANCE_DETAILS: {"status": "success", "data": [{"airway_bill_no": "SF522907212ITL", "order_no": "#1001", "price": "600.00"},
                                                        {"airway_bill_no": "SF522907213ITL", "order_no": "#1002", "price": "550.50"}]},
    E.STORES: {"status": "success", "data": [{"id": "34474", "store_name": "Scaleezy", "mobile_no": "8142424642", "platform_name": "api"}]},
    E.STORE_ORDER_LIST: {"status": "success", "data": ["123", "456"]},
    E.STORE_ORDER_DETAILS: {"status": "success", "data": {"4289479049381": {"awb_no": "1234", "order_number": "#1786", "total_amount": "90.00",
                                                                            "billing_name": "Testing", "products": [{"product_name": "Test", "product_quantity": "1"}]}}},
    E.NDR_ACTION: {"status": "success", "data": {"SDD1001008": {"status": "success", "remark": "reattempt/rto done successfully."}}},
}

ORDER_BODY = {
    "order_number": "SCZ-1001", "order_date": "2026-10-29", "total_amount": 1,
    "customer": {"name": "Ananya Rao", "address": "Flat 402, Lake View Apartments", "pincode": "560038", "city": "Bengaluru",
                 "state": "Karnataka", "phone": "9876543210", "email": "ananya@example.com"},
    "products": [{"name": "Silk Saree - Maroon", "sku": "SS-1", "quantity": 1, "price": 1, "hsn_code": "5007"}],
    "length": 30, "width": 25, "height": 5, "weight": 0.5, "payment_mode": "cod",
}


class FakeIThink:
    """Replaces ithink_http.post: records (path, data, base_url) and answers from RESPONSES."""

    def __init__(self, errors=None):
        self.calls = []
        self.errors = errors or {}

    async def post(self, path, data, base_url=None):
        self.calls.append((path, data, base_url))
        if path in self.errors:
            raise self.errors[path]
        return RESPONSES[path]

    def last(self, path):
        return next(data for p, data, _ in reversed(self.calls) if p == path)


def use_fake(errors=None) -> FakeIThink:
    fake = FakeIThink(errors)
    ithink_http.post = fake.post  # every iThink repository shares this client
    return fake


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake iThink) #####")
    try:
        print("=== Warehouses & locations ===")
        fake = use_fake()
        r = await client.get(f"{API}/states")
        assert r.status_code == 200 and [s["name"] for s in r.json()["states"]] == ["Andhra Pradesh", "Telangana"]
        assert fake.last(E.STATES) == {"country_id": "101"}
        r = await client.get(f"{API}/cities", params={"state_id": 36})
        assert r.status_code == 200 and r.json()["cities"][0] == {"id": 4492, "name": "Hyderabad"}
        r = await client.get(f"{API}/warehouses/94")
        assert r.status_code == 200 and r.json()["city"] == "Mumbai" and r.json()["status"] == "approved"
        r = await client.get(f"{API}/warehouses", params={"per_page": 1, "search": "mumbai"})
        body = r.json()
        assert r.status_code == 200 and body["warehouses"][0]["id"] == 94 and body["pagination"]["total"] == 1
        assert fake.last(E.WAREHOUSE_GET) == {}  # no warehouse_id = list all
        use_fake({E.WAREHOUSE_GET: IThinkAPIError(400, "Invalid Warehouse ID")})
        r = await client.get(f"{API}/warehouses")
        assert r.status_code == 200 and r.json()["warehouses"] == [] and r.json()["pagination"]["total"] == 0
        fake = use_fake()
        r = await client.post(f"{API}/warehouses", json={"company_name": "Scaleezy Boutique", "address1": "Shop 12, MG Road", "mobile": "9876543210",
                                                         "pincode": "500001", "city_id": 4492, "state_id": 36})
        assert r.status_code == 201 and r.json()["warehouse_id"] == 94
        assert fake.last(E.WAREHOUSE_ADD)["country_id"] == "101" and "address2" not in fake.last(E.WAREHOUSE_ADD)
        r = await client.post(f"{API}/warehouses", json={"company_name": "X", "address1": "Shop", "mobile": "123", "pincode": "5000", "city_id": 1, "state_id": 1})
        assert r.status_code == 422
        print("OK: states (sorted, title case), cities, get/add warehouse, validation")

        print("=== Pincode check ===")
        r = await client.get(f"{API}/pincode/560038")
        body = r.json()
        assert r.status_code == 200 and body["serviceable"] is True and len(body["couriers"]) == 2
        ekart = next(c for c in body["couriers"] if c["courier"] == "ekart")
        assert ekart == {"courier": "ekart", "prepaid": True, "cod": False, "pickup": False, "district": None, "state_code": None, "sort_code": None}
        assert fake.last(E.PINCODE_CHECK) == {"pincode": "560038"}
        use_fake({E.PINCODE_CHECK: IThinkAPIError(400, "The Pincode 999999 is not serviceable.")})
        r = await client.get(f"{API}/pincode/999999")
        assert r.status_code == 200 and r.json()["serviceable"] is False
        r = await client.get(f"{API}/pincode/12345")
        assert r.status_code == 422
        fake = use_fake()
        print("OK: per-courier flags, not serviceable -> false")

        print("=== Zone rates ===")
        r = await client.get(f"{API}/rates/zones", params={"from_pincode": "500001", "weight": 0.5, "product_mrp": 1499})
        body = r.json()
        assert r.status_code == 200 and body["zones"] == ["A", "B"]
        maruti = next(c for c in body["couriers"] if c["courier"] == "Maruti")
        assert maruti["rates"] == {"A": 37.4, "B": None}
        assert fake.last(E.RATE_ZONE)["payment_method"] == "prepaid"
        print("OK: zone letters, [] -> null")

        print("=== Orders ===")
        r = await client.post(f"{API}/orders", json={**ORDER_BODY, "pickup_address_id": 94, "courier": "delhivery"})
        body = r.json()
        assert r.status_code == 201 and body["awb"] == "1369010531020" and body["courier"] == "delhivery"
        sent = fake.last(E.ORDER_ADD)
        shipment = sent["shipments"][0]
        assert sent["pickup_address_id"] == "94" and shipment["return_address_id"] == "94" and sent["logistics"] == "delhivery"
        assert shipment["order_date"] == "29-10-2026" and shipment["payment_mode"] == "COD" and shipment["cod_amount"] == "1"
        assert shipment["is_billing_same_as_shipping"] == "yes" and shipment["billing_pin"] == "560038" and shipment["pin"] == "560038"
        r = await client.post(f"{API}/orders", json={**ORDER_BODY, "pickup_address_id": 94, "order_type": "reverse"})
        assert r.status_code == 422  # reverse must be prepaid
        r = await client.post(f"{API}/orders/sync", json=ORDER_BODY)
        assert r.status_code == 200 and r.json()["order_number"] == "SCZ-1001"
        synced = fake.last(E.ORDER_SYNC)
        assert "pickup_address_id" not in synced
        # iThink crashes on empty tax / HSN (and still saves an item-less order), so tax defaults to 0 and HSN is required.
        product = synced["shipments"][0]["products"][0]
        assert product["product_tax_rate"] == "0" and product["product_hsn_code"] == "5007"
        calls = len(fake.calls)
        no_hsn = {**ORDER_BODY, "products": [{k: v for k, v in ORDER_BODY["products"][0].items() if k != "hsn_code"}]}
        r = await client.post(f"{API}/orders/sync", json=no_hsn)
        assert r.status_code == 422 and len(fake.calls) == calls
        too_dear = {**ORDER_BODY, "products": [{**ORDER_BODY["products"][0], "price": 2}]}
        r = await client.post(f"{API}/orders/sync", json=too_dear)
        assert r.status_code == 422 and len(fake.calls) == calls  # ₹1 item price limit

        booked = RESPONSES[E.ORDER_ADD]
        RESPONSES[E.ORDER_ADD] = {"status": "success", "data": {"1": {"status": "Error", "remark": "Pincode not serviceable"}}}
        r = await client.post(f"{API}/orders", json={**ORDER_BODY, "pickup_address_id": 94})
        RESPONSES[E.ORDER_ADD] = booked
        assert r.status_code == 400 and r.json()["detail"]["message"] == "Pincode not serviceable"

        r = await client.get(f"{API}/orders", params={"start_date": "2026-10-01", "end_date": "2026-10-29"})
        order = r.json()["orders"][0]
        assert r.status_code == 200 and order["awb"] == "12345678984394" and order["charges"]["billed"] is False
        assert order["charges"]["total"] == 62.87 and order["products"][0]["quantity"] == 1
        assert fake.last(E.ORDER_DETAILS)["current_page"] == "1"
        r = await client.get(f"{API}/orders")
        assert r.status_code == 422  # needs a date range or AWBs
        r = await client.get(f"{API}/orders/count", params={"start_date": "2026-08-01", "end_date": "2026-10-29"})
        assert r.status_code == 200 and r.json()["total"] == 233
        r = await client.get(f"{API}/orders/count", params={"start_date": "2026-01-01", "end_date": "2026-10-29"})
        assert r.status_code == 422  # more than 3 months
        r = await client.get(f"{API}/orders/awbs", params={"start": "2026-10-29T10:00:00", "end": "2026-10-29T10:30:00"})
        assert r.status_code == 200 and r.json()["awbs"] == ["7801000000001", "8051000000002"]
        assert fake.last(E.ORDER_AWBS) == {"start_date_time": "2026-10-29 10:00:00", "end_date_time": "2026-10-29 10:30:00"}
        r = await client.get(f"{API}/orders/awbs", params={"start": "2026-10-29T10:00:00", "end": "2026-10-29T11:00:00"})
        assert r.status_code == 422
        r = await client.post(f"{API}/orders/cancel", json={"awb_numbers": ["1369010531020", "1369010531021"]})
        body = r.json()
        assert r.status_code == 200 and body["success"] is False and body["message"] == "1 of 2 order(s) cancelled"
        assert [x["key"] for x in body["results"]] == ["1369010531020", "1369010531021"]
        assert fake.last(E.ORDER_CANCEL) == {"awb_numbers": "1369010531020,1369010531021"}
        r = await client.post(f"{API}/orders/update-payment", json={"awb_number": "1369010531020"})
        assert r.status_code == 200 and r.json()["message"] == "Order Payment Updated"
        r = await client.get(f"{API}/orders/track", params={"awb_numbers": "1369010033902"})
        ship = r.json()["shipments"][0]
        assert r.status_code == 200 and ship["current_status"] == "In Transit" and ship["scans"][0]["status"] == "In Transit"
        assert fake.calls[-1][2] == ITHINK_TRACK_BASE_URL
        r = await client.get(f"{API}/orders/track", params={"awb_numbers": ",".join(f"12345678{i:02d}" for i in range(11))})
        assert r.status_code == 422
        print("OK: create (paid) payload, reverse rule, failed booking, sync, list, count, AWB window, cancel, payment, track")

        print("=== Shipping documents ===")
        r = await client.get(f"{API}/shipping/label", params={"awb_numbers": "1369010531020", "page_size": "A6", "show_cod_prepaid": True})
        assert r.status_code == 200 and r.json()["file_url"].endswith("label.pdf")
        assert fake.last(E.LABEL) == {"awb_numbers": "1369010531020", "page_size": "A6", "display_cod_prepaid": "1",
                                      "display_shipper_mobile": "", "display_shipper_address": ""}
        for doc in ("manifest", "invoice"):
            r = await client.get(f"{API}/shipping/{doc}", params={"awb_numbers": "1369010531020"})
            assert r.status_code == 200 and r.json()["document"] == doc
        r = await client.get(f"{API}/shipping/label", params={"awb_numbers": "bad awb!"})
        assert r.status_code == 422
        print("OK: label options, manifest, invoice, AWB validation")

        print("=== NDR ===")
        r = await client.post(f"{API}/ndr", json={"shipments": [{"awb_number": "SDD1001008", "action": "reattempt", "reattempt_date": "2026-11-01", "address_type": "home"}]})
        assert r.status_code == 200 and r.json()["success"] is True
        sent = fake.last(E.NDR_ACTION)["shipments"][0]
        assert sent["ndr_action"] == "1" and sent["reattempt_address_type"] == "1" and sent["reattempt_date"] == "2026-11-01"
        r = await client.post(f"{API}/ndr", json={"shipments": [{"awb_number": "SDD1001008", "action": "rto"}]})
        assert r.status_code == 422  # RTO needs a remark
        print("OK: reattempt payload, RTO rule")

        print("=== Remittance ===")
        r = await client.get(f"{API}/remittances", params={"date": "2026-10-20"})
        assert r.status_code == 200 and r.json()["remittances"][0]["cod_remitted"] == 1150.5
        r = await client.get(f"{API}/remittances/details", params={"date": "2026-10-20"})
        assert r.status_code == 200 and r.json()["total_amount"] == 1150.5
        use_fake({E.REMITTANCE: IThinkAPIError(400, "No data found.")})
        r = await client.get(f"{API}/remittances", params={"date": "2026-10-21"})
        assert r.status_code == 200 and r.json()["total"] == 0 and r.json()["message"] == "No data found."
        print("OK: summary, details total, 'No data found' -> empty")

        print("=== Stores ===")
        fake = use_fake()
        r = await client.get(f"{API}/stores")
        assert r.status_code == 200 and r.json()["stores"][0] == {"id": 34474, "name": "Scaleezy", "mobile": "8142424642", "email": None,
                                                                  "website": None, "url": None, "platform": "api"}
        r = await client.get(f"{API}/stores/platforms")
        assert r.status_code == 200 and {"id": 2, "name": "Shopify"} in r.json()
        r = await client.get(f"{API}/stores/orders", params={"platform_id": 2, "start_date": "2026-10-01", "end_date": "2026-10-29"})
        assert r.status_code == 200 and r.json()["order_numbers"] == ["123", "456"]
        r = await client.get(f"{API}/stores/orders/details", params={"platform_id": 2, "order_numbers": "4289479049381"})
        assert r.status_code == 200 and r.json()["orders"][0]["customer_name"] == "Testing"
        print("OK: stores, platforms, order list, order details")

        print("=== Errors ===")
        use_fake({E.STATES: IThinkAPIError(400, "Invalid access token")})
        r = await client.get(f"{API}/states")
        assert r.status_code == 502
        use_fake({E.WAREHOUSE_GET: IThinkAPIError(400, "Invalid Warehouse Id.")})
        r = await client.get(f"{API}/warehouses/1")
        assert r.status_code == 400 and r.json()["detail"]["message"] == "Invalid Warehouse Id."
        print("OK: bad credentials -> 502, bad input -> 400")
    finally:
        del ithink_http.post  # back to the real client method


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real iThink, read-only and free) #####")
    if not settings.ITHINK_ACCESS_TOKEN.get_secret_value() or not settings.ITHINK_SECRET_KEY.get_secret_value():
        print("Skipped: ITHINK_ACCESS_TOKEN / ITHINK_SECRET_KEY not set in .env")
        return
    today = date.today()

    async def show(label, r, summary):
        print(f"{label}: HTTP {r.status_code} | {summary(r.json()) if r.status_code < 400 else r.json().get('detail')}")

    r = await client.get(f"{API}/states")
    await show("states", r, lambda b: f"{b['total']} states")
    assert r.status_code == 200 and r.json()["total"] > 30
    telangana = next(s for s in r.json()["states"] if s["name"].lower() == "telangana")
    r = await client.get(f"{API}/cities", params={"state_id": telangana["id"]})
    await show("cities", r, lambda b: f"{b['total']} cities in Telangana")
    assert r.status_code == 200 and r.json()["total"] > 0
    r = await client.get(f"{API}/warehouses")
    await show("warehouses", r, lambda b: [(w["id"], w["company_name"], w["status"]) for w in b["warehouses"]])
    assert r.status_code == 200
    r = await client.get(f"{API}/pincode/560038")
    await show("pincode 560038", r, lambda b: f"serviceable {b['serviceable']}, {len(b['couriers'])} couriers")
    # On our account iThink currently answers every PIN with "Error occurred while fetching Records." (their side).
    assert r.status_code == 200 or r.status_code == 400 and "fetching records" in r.json()["detail"]["message"].lower()
    r = await client.get(f"{API}/rates/zones", params={"from_pincode": "500001", "weight": 0.5, "product_mrp": 1499})
    await show("zone rates", r, lambda b: f"{len(b['couriers'])} couriers, zones {b['zones']}")
    assert r.status_code == 200
    r = await client.get(f"{API}/stores")
    await show("stores", r, lambda b: [s["name"] for s in b["stores"]])
    assert r.status_code == 200
    r = await client.get(f"{API}/remittances", params={"date": (today - timedelta(days=1)).isoformat()})
    await show("remittances", r, lambda b: f"{b['total']} ({b['message'] or 'ok'})")
    assert r.status_code == 200
    r = await client.get(f"{API}/remittances/details", params={"date": (today - timedelta(days=1)).isoformat()})
    await show("remittance details", r, lambda b: f"{b['total']} shipments ({b['message'] or 'ok'})")
    assert r.status_code == 200
    r = await client.get(f"{API}/orders/count", params={"start_date": (today - timedelta(days=89)).isoformat(), "end_date": today.isoformat()})
    await show("order count", r, lambda b: b["total"])
    assert r.status_code == 200
    r = await client.get(f"{API}/orders", params={"start_date": (today - timedelta(days=30)).isoformat(), "end_date": today.isoformat()})
    await show("orders", r, lambda b: f"{b['pagination']['count']} on page 1")
    assert r.status_code == 200
    r = await client.get(f"{API}/orders/awbs", params={"start": f"{today}T10:00:00", "end": f"{today}T10:30:00"})
    await show("AWBs", r, lambda b: f"{b['total']} ({b['message'] or 'ok'})")
    assert r.status_code == 200
    r = await client.get(f"{API}/orders/track", params={"awb_numbers": "1234567890123"})
    await show("track unknown AWB", r, lambda b: b)
    assert r.status_code == 400  # "No airway bill found" from the tracking host
    r = await client.get(f"{API}/shipping/label", params={"awb_numbers": "1234567890123"})
    await show("label unknown AWB", r, lambda b: b)
    assert r.status_code == 400
    # Not run live: create (books + charges), sync, cancel, update payment, NDR and add warehouse change the iThink account.


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await run_offline_tests(client)
        if "--live" in sys.argv:
            await run_live_tests(client)
        else:
            print("\n(Live iThink tests skipped; run with --live to include them)")

    await ithink_http.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
