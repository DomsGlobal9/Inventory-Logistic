"""Booking with the REAL Shiprocket and iThink code, end to end. Only the internet is replaced: two small
servers answer in the partners' own shapes, so every header, field and error goes through our connectors.
Nothing leaves this computer.

    python resources/tests/test_real_connectors.py

WALLET_TEST_DATABASE_URL=postgresql://... runs it on a throwaway Postgres database.
"""
import asyncio
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.boutique_app.shipment_partners import shipment_partners
from src.config.env_config import settings
from src.core import db
from src.inventory_app.inventory_client import InventoryHttpClient, InventoryTokenSigner
from src.inventory_app.models import parcels as parcels_table
from src.inventory_app.services import inventory_service
from src.ithink_app.ithink_client import ithink_http
from src.main import app
from src.shiprocket_app.shiprocket_auth_app.services import shiprocket_auth_service
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.wallet_app import nightly
from src.wallet_app.balances import partner_accounts
from test_inventory_integration import SECRET, FakeInventory, rsa_keys
from test_shipping_wallet import World

now = lambda: datetime.now(timezone.utc)  # noqa: E731


class Internet:
    """apiv2.shiprocket.in and my.ithinklogistics.com, as small as they can be."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.sr_orders, self.it_orders = {}, {}
        self.sr_rate, self.it_rate, self.it_freight = "50.00", "42.00", None
        self.password_ok, self.logins = True, 0
        self.sr_create = self.sr_assign = self.it_add = None  # a special answer for the next call
        self.sr_lost_after = False      # Shiprocket books, and the line drops
        self.it_lost_after = False
        self.status = {}                # awb -> the partner's words
        self.balance = "5000.00"
        self.calls = []
        self.pickups, self.warehouses = [], []
        self.ndr, self.ndr_answer = [], httpx.Response(202, json={"status": "Data Updated Sucessfully"})  # their spelling

    # ---------- Shiprocket ----------

    def shiprocket(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split("/v1/external", 1)[1]
        body = json.loads(request.content) if request.content else {}
        self.calls.append(("shiprocket", request.method, path))
        if path == "/auth/login":
            self.logins += 1
            if not self.password_ok:
                return httpx.Response(403, json={"message": "Invalid email and password combination", "status_code": 403})
            return httpx.Response(200, json={"token": "T0K3N", "email": body["email"], "company_id": 25149})
        if request.headers.get("authorization") != "Bearer T0K3N":
            return httpx.Response(401, json={"message": "Token not found"})
        if path == "/courier/serviceability/":
            q = request.url.params
            assert q["pickup_postcode"] == "500001" and q["cod"] in "01"
            return httpx.Response(200, json={"status": 200, "data": {"available_courier_companies": [
                {"courier_company_id": 10, "courier_name": "Blue Dart", "rate": self.sr_rate, "freight_charge": self.sr_rate, "rto_charges": "44.50",
                 "cod": 1, "cod_charges": 0, "estimated_delivery_days": "3", "is_surface": False, "blocked": 0}]}})
        if path == "/orders/create/adhoc":
            if self.sr_create:
                answer, self.sr_create = self.sr_create, None
                return answer
            assert body["pickup_location"] == "Primary" and body["order_id"] not in self.sr_orders, "sent twice"
            n = 7000 + len(self.sr_orders)
            self.sr_orders[body["order_id"]] = {"id": n, "shipment": n + 1000, "awb": None, "status": "NEW", "body": body}
            return httpx.Response(200, json={"order_id": n, "shipment_id": n + 1000, "status": "NEW", "status_code": 1, "awb_code": ""})
        order = lambda key, value: next((o for o in self.sr_orders.values() if o[key] == value), None)  # noqa: E731
        if path == "/courier/assign/awb":
            if self.sr_assign:
                answer, self.sr_assign = self.sr_assign, None
                return answer
            o = order("shipment", int(body["shipment_id"]))
            o["awb"], o["status"] = f"SR{o['id']}", "AWB ASSIGNED"
            if self.sr_lost_after:
                self.sr_lost_after = False
                raise httpx.ReadTimeout("no answer", request=request)
            return httpx.Response(200, json={"awb_assign_status": 1, "response": {"data": {
                "awb_code": o["awb"], "courier_company_id": 10, "courier_name": "Blue Dart", "shipment_id": o["shipment"], "order_id": o["id"]}}})
        if path == "/courier/generate/pickup":
            return httpx.Response(200, json={"pickup_status": 1, "response": {"pickup_scheduled_date": "2026-12-12 10:00:00", "data": "Pickup confirmed"}})
        if path == "/courier/generate/label":
            return httpx.Response(200, json={"label_created": 1, "label_url": "https://sr-labels.test/l.pdf", "response": "ok"})
        if path.startswith("/courier/track/awb/"):
            words = self.status.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"tracking_data": {"shipment_track": [{"current_status": words}] if words else [], "shipment_track_activities": []}})
        if path.startswith("/ndr/") and path.endswith("/action"):
            self.ndr.append((path.split("/")[2], body))
            return self.ndr_answer
        if path == "/settings/company/addpickup":
            assert set(body) >= {"pickup_location", "name", "email", "phone", "address", "city", "state", "country", "pin_code"}, body
            self.pickups.append({**body, "phone_verified": 0})
            return httpx.Response(200, json={"success": True, "pickup_id": 1856901, "address": {"pickup_code": body["pickup_location"], "phone_verified": 0}})
        if path == "/settings/company/pickup":
            return httpx.Response(200, json={"data": {"shipping_address": self.pickups}})
        if path == "/orders/cancel":
            for n in body["ids"]:
                order("id", n)["status"] = "CANCELED"
            return httpx.Response(204)
        if path == "/orders":
            found = [(k, o) for k, o in self.sr_orders.items() if request.url.params.get("search", "") in k]
            return httpx.Response(200, json={"data": [{"id": o["id"], "channel_order_id": k, "status": o["status"], "shipments": [
                {"id": o["shipment"], "awb": o["awb"] or "", "courier": "Blue Dart" if o["awb"] else ""}]} for k, o in found], "meta": {}})
        if path == "/account/details/wallet-balance":
            return httpx.Response(200, json={"data": {"balance_amount": self.balance}})
        if path == "/account/details/statement":
            rows = [{"awb_code": o["awb"], "debit_amount": self.sr_rate, "credit_amount": "0.00"} for o in self.sr_orders.values() if o["awb"]]
            return httpx.Response(200, json={"data": rows, "meta": {"pagination": {"total_pages": 1, "current_page": 1}}})
        raise AssertionError(f"Shiprocket was asked for {path}")

    # ---------- iThink ----------

    def ithink(self, request: httpx.Request) -> httpx.Response:
        path, data = request.url.path.split("/api_v3", 1)[1], json.loads(request.content)["data"]
        assert data["access_token"] == "it-token" and data["secret_key"] == "it-secret"
        self.calls.append(("ithink", "POST", path))
        ok = lambda body: httpx.Response(200, json={"status": "success", "status_code": 200, **body})  # noqa: E731
        bad = lambda message: httpx.Response(200, json={"status": "error", "status_code": 400, "html_message": message})  # noqa: E731
        if path == "/rate/check.json":
            return ok({"data": [{"logistic_name": "Delhivery", "service_type": "Surface", "prepaid": "Y", "cod": "Y", "pickup": "Y", "rate": self.it_rate,
                                 "freight_charges": self.it_freight or self.it_rate, "cod_charges": "0", "delivery_tat": "4"}], "edd_date": {"max_edd": "2026-12-15"}})
        if path == "/state/get.json":
            return ok({"data": [{"id": "36", "state_name": "TELANGANA"}, {"id": "28", "state_name": "Andhra Pradesh"}, {"id": "33", "state_name": "Tamil Nadu"}]})
        if path == "/city/get.json":
            return ok({"data": [{"id": n, "city_name": c} for n, c in {"36": [("4492", "HYDERABAD")], "28": [("51", "Eluru"), ("52", "Vijayawada")],
                                                                          "33": [("61", "Tiruchirapally")]}[str(data["state_id"])]]})
        if path == "/warehouse/add.json":
            self.warehouses.append({**data, "id": str(501 + len(self.warehouses)), "status": "pending"})
            return ok({"warehouse_id": 500 + len(self.warehouses)})
        if path == "/warehouse/get.json":
            return ok({"data": [x for x in self.warehouses if x["id"] == str(data["warehouse_id"])]})
        if path == "/order/add.json":
            if self.it_add:
                answer, self.it_add = self.it_add, None
                return answer
            s = data["shipments"][0]
            assert data["pickup_address_id"] == "94" and data["logistics"] == "delhivery" and s["order"] not in self.it_orders
            self.it_orders[s["order"]] = {"awb": f"1369{len(self.it_orders):06d}", "cancelled": False, "sent": s}
            if self.it_lost_after:
                self.it_lost_after = False
                raise httpx.ReadTimeout("no answer", request=request)
            awb = self.it_orders[s["order"]]["awb"]
            return ok({"data": {"1": {"status": "Success", "remark": "", "waybill": awb, "refnum": s["order"], "logistic_name": "Delhivery",
                                      "tracking_url": f"https://track.test/{awb}"}}})
        if path == "/order/get_details.json":
            wanted = [x for x in data["awb_number_list"].split(",") if x]
            rows = {o["awb"]: {"awb_no": o["awb"], "order": k, "logistic": "Delhivery", "billed_total_charges": self.it_rate}
                    for k, o in self.it_orders.items() if (o["awb"] in wanted if wanted else k == data["order_no"])}
            return ok({"data": rows}) if rows else bad("No data found.")
        if path == "/order/cancel.json":
            awbs = data["awb_numbers"].split(",")
            for o in self.it_orders.values():
                o["cancelled"] = o["cancelled"] or o["awb"] in awbs
            return ok({"data": {str(i + 1): {"status": "Success", "remark": "", "refnum": ""} for i in range(len(awbs))}})
        if path == "/order/track.json":
            return ok({"data": {awb: {"message": "success", "awb_no": awb, "current_status": self.status.get(awb, "Manifested"), "last_scan_details": {}}
                                for awb in data["awb_number_list"].split(",")}})
        if path == "/shipping/label.json":
            return ok({"file_name": "https://it-labels.test/l.pdf"})
        raise AssertionError(f"iThink was asked for {path}")

    def standing(self):
        """Orders with a courier that nobody cancelled, at both partners."""
        return ([k for k, o in self.sr_orders.items() if o["awb"] and o["status"] != "CANCELED"]
                + [k for k, o in self.it_orders.items() if not o["cancelled"]])


TESTS = []


def case(title):
    def add(fn):
        TESTS.append((title, fn))
        return fn
    return add


async def older(w, parcel_id, minutes=6):
    await w.age_attempts(parcel_id, minutes=minutes)


@case("iThink, the cheapest: booked, labelled, charged, and Inventory is told")
async def _(w, net):
    shop = await w.shop(50000)
    p = await w.send(shop, "ic-1", cod=1)
    assert p["state"] == "BOOKED" and p["awb"] == "1369000000" and p["price_paise"] == 6136 and p["can"]["has_label"], p
    sent = next(iter(net.it_orders.values()))["sent"]
    assert sent["payment_mode"] == "COD" and sent["cod_amount"] == "1" and sent["pin"] == "520001" and sent["order"].startswith("DSP-000001-")
    told = w.inventory.calls[-1]["body"]
    assert told["status"] == "BOOKED" and told["label_url"] == "https://it-labels.test/l.pdf" and told["tracking_url"].startswith("https://")
    assert (await w.get("/inventory/parcels/ic-1"))["label_url"] == "https://it-labels.test/l.pdf"


@case("Shiprocket, the cheapest: order, courier, pickup request and label; its own return price is the one shown")
async def _(w, net):
    net.it_rate = "90.00"
    shop = await w.shop(50000)
    p = await w.send(shop, "sc-1")
    assert p["state"] == "BOOKED" and p["awb"] == "SR7000" and p["return_price_paise"] == 4450 + 801, p
    asked = [c[2] for c in net.calls if c[0] == "shiprocket"]
    assert asked.count("/auth/login") == 1 and asked[-4:] == ["/orders/create/adhoc", "/courier/assign/awb", "/courier/generate/pickup", "/courier/generate/label"], asked


@case("a refusal from iThink in its own way (HTTP 200, status Error): Shiprocket books it")
async def _(w, net):
    shop = await w.shop(50000)
    net.it_add = httpx.Response(200, json={"status": "success", "data": {"1": {"status": "Error", "remark": "Pincode not serviceable", "refnum": ""}}})
    p = await w.send(shop, "ir-1")
    assert p["state"] == "BOOKED" and p["awb"].startswith("SR") and len(net.standing()) == 1 and await w.wallet(shop) == (50000 - 6136, 0)


@case("Shiprocket takes the order and refuses the courier, both ways it can say so: cancelled there, iThink books")
async def _(w, net):
    net.sr_rate = "40.00"
    refusals = [httpx.Response(200, json={"awb_assign_status": 0, "response": {"data": {"awb_assign_error": "Courier not available"}}}),
                httpx.Response(422, json={"message": "Courier not serviceable", "errors": {"courier_id": ["not available"]}})]
    for n, refusal in enumerate(refusals):
        shop = await w.shop(50000)
        net.sr_assign = refusal
        p = await w.send(shop, f"sl-{n}")
        assert p["state"] == "BOOKED" and p["awb"].startswith("1369"), p
    assert [o["status"] for o in net.sr_orders.values()] == ["CANCELED", "CANCELED"] and len(net.standing()) == 2


@case("Shiprocket's account is out of money, in its own words: the parcel waits for us, not the shop")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000, both=False)
    net.sr_assign = httpx.Response(200, json={"awb_assign_status": 0, "response": {"data": {"awb_assign_error": "Wallet balance is insufficient"}}})
    p = await w.send(shop, "sm-1")
    assert p["state"] == "WAITING_FOR_SCALEEZY" and await w.wallet(shop) == (50000, 4000 + 1000 + 900), p


@case("the line drops after iThink booked: found by our number, charged once, one courier")
async def _(w, net):
    shop = await w.shop(50000)
    net.it_lost_after = True
    assert (await w.send(shop, "it-1"))["state"] == "UNKNOWN"
    await w.check_now("it-1")
    await w.round()
    p = await w.parcel(shop, "it-1")
    assert p["state"] == "BOOKED" and p["awb"] == "1369000000" and len(net.standing()) == 1 and await w.wallet(shop) == (50000 - 6136, 0), p


@case("the line drops after Shiprocket booked: found, and then its pickup is asked for and the label fetched")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000)
    net.sr_lost_after = True
    assert (await w.send(shop, "st-1"))["state"] == "UNKNOWN"
    await w.check_now("st-1")
    await w.round()
    p = await w.parcel(shop, "st-1")
    assert p["state"] == "BOOKED" and p["awb"] == "SR7000" and len(net.standing()) == 1 and net.it_orders == {}, p
    assert ("shiprocket", "POST", "/courier/generate/pickup") in net.calls


@case("Shiprocket falls over (HTTP 500) before it took the order: not there after 5 minutes, so sent again, once")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000)
    net.sr_create = httpx.Response(500, text="Server Error")
    assert (await w.send(shop, "s5-1"))["state"] == "UNKNOWN"
    await older(w, "s5-1")
    await w.round()
    assert (await w.parcel(shop, "s5-1"))["state"] == "BOOKED" and len(net.standing()) == 1


@case("Shiprocket answers OK with only a message (a wrong pickup name): staff read that message in the end")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000, both=False)
    words = "Wrong Pickup location entered. Please choose one location from the data given"
    for _ in range(3):
        net.sr_create = httpx.Response(200, json={"message": words, "data": {"data": []}})
        if _ == 0:
            await w.send(shop, "wp-1")
        else:
            await older(w, "wp-1")
            await w.round()
    await older(w, "wp-1")
    await w.round()
    row = await w.get("/inventory/parcels/wp-1")
    assert row["state"] == "NEEDS_ATTENTION" and "Wrong Pickup location" in row["problem"], row["problem"]
    assert await w.wallet(shop) == (50000, 0)


@case("a wrong field: Shiprocket's own list of what is wrong is kept")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000, both=False)
    net.sr_create = httpx.Response(422, json={"message": "Oops! Invalid Data.", "errors": {"billing_phone": ["The billing phone is invalid."]}})
    p = await w.send(shop, "wf-1")
    assert p["state"] == "NEEDS_ATTENTION" and "billing phone is invalid" in p["message"], p


@case("Shiprocket refuses our password: iThink carries on, Shiprocket is asked once, staff are told")
async def _(w, net):
    net.password_ok, net.sr_rate = False, "10.00"
    shop = await w.shop(100000)
    for n in range(5):
        assert (await w.send(shop, f"pw-{n}"))["state"] == "BOOKED"
        await partner_accounts.read_all()
        await nightly.run(shipment_partners)
    assert net.logins == 1 and len(net.it_orders) == 5, net.logins
    told = await w.issues("partner-login")
    assert len(told) == 1 and "refuses our login" in told[0]["message"]
    only_sr = await w.shop(50000, both=False)
    p = await w.send(only_sr, "pw-x")
    assert p["state"] == "NEEDS_ATTENTION" and "not answering" in p["message"] and await w.wallet(only_sr) == (50000, 0)


@case("cancel at each partner: confirmed there, money back here")
async def _(w, net):
    shop = await w.shop(50000)
    await w.send(shop, "cc-1")
    net.it_rate = "90.00"
    await w.send(shop, "cc-2")
    for parcel_id in ("cc-1", "cc-2"):
        assert (await w.post(f"/inventory/shops/{shop}/parcels/{parcel_id}/cancel", {"by": "Ravi"}))["status"] == "CANCELLED"
    assert net.standing() == [] and await w.wallet(shop) == (50000, 0)


@case("the shop picks the courier: both partners' real answers become prices, and the dearer one it picks is the one booked")
async def _(w, net):
    shop = await w.shop(50000)
    for n, pick in enumerate(("Blue Dart", "Delhivery Surface")):
        p = await w.send(shop, f"pk-{n}", choose_courier=True)
        assert p["state"] == "WAITING_FOR_COURIER" and len(net.sr_orders) + len(net.it_orders) == n
        page = f"/inventory/shops/{shop}/parcels/pk-{n}"
        options = (await w.get(f"{page}/prices"))["options"]
        assert [(o["courier_name"], o["price_paise"], o["estimated_delivery_days"]) for o in options] == [
            ("Delhivery Surface", 6136, 4), ("Blue Dart", 7080, 3)], options
        assert options[1]["return_price_paise"] == 5251  # ₹44.50 + GST, from Shiprocket's own answer
        p = await w.post(f"{page}/book", {"price_id": next(o["price_id"] for o in options if o["courier_name"] == pick), "by": "Ravi"})
        assert p["state"] == "BOOKED" and p["can"]["has_label"], p
    assert len(net.sr_orders) == len(net.it_orders) == 1 and await w.wallet(shop) == (50000 - 7080 - 6136, 0)


@case("iThink's real answer, GST in its rate: the shop's price has GST once")
async def _(w, net):
    await w.post("/staff/money/settings", {"ithink_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    net.it_rate, net.it_freight, net.sr_rate = "148.73", 117.25, "247.22"
    shop = await w.shop(50000)
    p = await w.send(shop, "gs-1")
    assert p["state"] == "BOOKED" and p["price_paise"] == 16053 and p["return_price_paise"] == 14873, p


@case("a shop's store is registered through both partners' real calls, and used once approved and verified")
async def _(w, net):
    from src.store_app.services import store_service
    await w.post("/staff/money/settings", {"store_registration": True, "by": "test"}, method="PUT")
    try:
        store = {"name": "Main Store", "contact_name": "Jyoti", "phone": "9876543210", "email": "a@b.example", "pincode": "500034",
                 "address": "Shop 12, Road No 3, Banjara Hills, Opposite the Old Water Tank, Near City Market, Second Floor"}
        await w.post("/inventory/shops/real-1/stores/main", store, method="PUT")
        sr, it = net.pickups[0], net.warehouses[0]
        assert sr["pickup_location"] == "SCZ-S1 Main Store" and sr["city"] == "Hyderabad" and len(sr["address"]) <= 80 and sr["address_2"], sr
        assert (it["company_name"], it["state_id"], it["city_id"], it["pincode"]) == ("Main Store (SCZ-S1)", "36", "4492", "500034"), it
        assert (await w.get("/inventory/shops/real-1/stores"))[0]["status"] == "IN_PROGRESS"
        await store_service.work()
        assert (await w.get("/inventory/shops/real-1/stores"))[0]["status"] == "IN_PROGRESS"
        it["status"], sr["phone_verified"] = "approved", 1
        await store_service.work()
        link = (await w.get("/inventory/shops/real-1/pickups"))[0]
        assert link["shiprocket_location"] == "SCZ-S1 Main Store" and link["ithink_warehouse_id"] == 501, link
        assert len(net.pickups) == len(net.warehouses) == 1
        # iThink's list has the town's old name or another spelling (seen in its real list, 11 Dec 2026).
        for n, (pin, city_id) in enumerate((("520001", "52"), ("620001", "61"))):  # our list calls them NTR and Tiruchirappalli
            await w.post(f"/inventory/shops/real-1/stores/s{n}", {**store, "pincode": pin}, method="PUT")
            assert net.warehouses[-1]["city_id"] == city_id and net.warehouses[-1]["pincode"] == pin, net.warehouses[-1]
    finally:
        await w.post("/staff/money/settings", {"store_registration": False, "by": "test"}, method="PUT")


@case("a failed delivery is answered at Shiprocket in its own words; what it refuses is said, never taken as done")
async def _(w, net):
    shop, day = await w.shop(50000), (date.today() + timedelta(days=1)).isoformat()
    net.it_rate = "90.00"
    await w.send(shop, "nd-1")
    awb = (await w.parcel(shop, "nd-1"))["awb"]
    assert awb.startswith("SR")
    net.status[awb] = "Undelivered"
    await w.sql(update(parcels_table).values(tracked_at=now() - timedelta(hours=1)))
    await inventory_service.worker_round(track=True)
    page = f"/inventory/shops/{shop}/parcels/nd-1/failed-delivery"
    again = {"action": "reattempt", "reattempt_date": day, "phone": "9123456789", "address": "Flat 5, Lake Road", "by": "Ravi"}
    await w.post(page, again)
    assert net.ndr[-1] == (awb, {"action": "re-attempt", "comments": f"Please deliver again on {day}", "deferred_date": day,
                                 "phone": "9123456789", "address1": "Flat 5, Lake Road"}), net.ndr
    await w.post(page, {"action": "return", "remark": "Customer refused", "by": "Ravi"})
    assert net.ndr[-1] == (awb, {"action": "return", "comments": "Customer refused"}), net.ndr
    for status, body, code in ((422, {"message": "Shipment is not in NDR"}, 409), (200, {"status": "Unsuccessful"}, 409),
                               (200, {"status": False, "message": "Try later"}, 409), (200, [], 409), (500, {"message": "oops"}, 502)):
        net.ndr_answer = httpx.Response(status, json=body)
        said = str(await w.post(page, again, expect=code))
        assert "hiprocket" not in said, said
    assert len(await w.issues("delivery-failed")) == 1
    net.ndr_answer = httpx.Response(202, json={"status": "Data Updated Sucessfully"})
    await w.post(page, again)
    assert await w.issues("delivery-failed") == []


@case("tracking in each partner's words, a hundred and twenty parcels in one round")
async def _(w, net):
    shop = await w.shop(wallet=False)
    ids = [f"tr-{n}" for n in range(120)]
    for start in range(0, 120, 40):
        await w.send(shop, *ids[start:start + 40])
    for order in net.it_orders.values():
        net.status[order["awb"]] = "Delivered"
    await w.sql(update(parcels_table).values(tracked_at=now() - timedelta(hours=1)))
    await inventory_service.worker_round(track=True)
    counts = (await w.get(f"/inventory/shops/{shop}/shipping-summary"))["tabs"]
    assert counts["delivered"] == 120, counts


@case("Shiprocket is down: its 60 parcels do not hold up iThink's")
async def _(w, net):
    shop = await w.shop(wallet=False)
    net.it_rate = "90.00"
    await w.send(shop, *[f"dn-s{n}" for n in range(60)])
    net.it_rate = "42.00"
    await w.send(shop, *[f"dn-i{n}" for n in range(5)])
    for order in net.it_orders.values():
        net.status[order["awb"]] = "Delivered"
    await w.sql(update(parcels_table).values(tracked_at=now() - timedelta(hours=1)))
    net.password_ok = False
    shiprocket_auth_service.invalidate()
    await inventory_service.worker_round(track=True)
    tabs = (await w.get(f"/inventory/shops/{shop}/shipping-summary"))["tabs"]
    assert tabs["delivered"] == 5 and tabs["to_hand_over"] == 60 and net.logins == 2, (tabs, net.logins)


@case("our balance is read, and the night's bills match what we booked")
async def _(w, net):
    net.sr_rate = "40.00"
    shop = await w.shop(50000)
    await w.send(shop, "nb-1")
    net.sr_rate, net.it_rate = "90.00", "42.00"
    await w.send(shop, "nb-2")
    await partner_accounts.read_all()
    rows = {r["account"]: r["balance_paise"] for r in await w.get("/staff/money/accounts")}
    assert rows["shiprocket"] == 500000, rows
    net.sr_rate = "40.00"
    assert (await nightly.run(shipment_partners))["bills"] == 0
    net.it_rate = "60.00"  # iThink billed more than it quoted
    assert (await nightly.run(shipment_partners))["bills"] == 1 and "₹60" in (await w.issues("bill-differs"))[0]["message"]


async def run_tests():
    url = os.environ.get("WALLET_TEST_DATABASE_URL")
    engine = db.build_engine(url) if url else create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    print(f"Database: {engine.url.render_as_string(hide_password=True)}\n")
    private, _ = rsa_keys()
    net, inventory = Internet(), FakeInventory()
    saved = (settings.USEREMAIL, settings.USERPASSWORD, settings.ITHINK_ACCESS_TOKEN, settings.ITHINK_SECRET_KEY, settings.INVENTORY_EVENTS_SECRET,
             inventory_service.http, shiprocket_http._client, ithink_http._client)
    settings.USEREMAIL, settings.USERPASSWORD = "api-user@example.com", SecretStr("dummy")
    settings.ITHINK_ACCESS_TOKEN, settings.ITHINK_SECRET_KEY = SecretStr("it-token"), SecretStr("it-secret")
    settings.INVENTORY_EVENTS_SECRET = SecretStr(SECRET)
    inventory_service.http = InventoryHttpClient(signer=InventoryTokenSigner(private_key=private, key_id="t"), base_url="https://inventory.test/api",
                                                 transport=httpx.MockTransport(inventory.handler))
    shiprocket_http._client = httpx.AsyncClient(transport=httpx.MockTransport(net.shiprocket))
    ithink_http._client = httpx.AsyncClient(transport=httpx.MockTransport(net.ithink))
    failed = []
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=120) as client:
            for title, test in TESTS:
                await db.create_tables()
                async with engine.begin() as conn:
                    await conn.run_sync(db.metadata.drop_all)
                await db.create_tables()
                net.reset()
                inventory.calls.clear()
                shiprocket_auth_service._token = shiprocket_auth_service._refused = shiprocket_auth_service._refused_until = None
                w = World(client, None, inventory, engine)
                # The amounts in these tests were worked out with GST added to both partners' rates.
                await w.post("/staff/money/settings", {"ithink_rate_includes_gst": False, "by": "test"}, method="PUT")
                try:
                    await test(w, net)
                    from src.wallet_app.ledger import ledger
                    assert await ledger.check() == [], "the books do not add up"
                    print(f"OK    {title}")
                except Exception as exc:
                    failed.append(title)
                    import traceback
                    where = [f for f in traceback.extract_tb(exc.__traceback__) if "test_real_connectors" in f.filename][-1]
                    print(f"FAIL  {title}\n      line {where.lineno}: {where.line}\n      {exc.__class__.__name__}: {str(exc)[:700]}")
    finally:
        (settings.USEREMAIL, settings.USERPASSWORD, settings.ITHINK_ACCESS_TOKEN, settings.ITHINK_SECRET_KEY, settings.INVENTORY_EVENTS_SECRET,
         inventory_service.http, shiprocket_http._client, ithink_http._client) = saved
        await db.close_engine()
    if failed:
        print(f"\n{len(failed)} of {len(TESTS)} FAILED")
        sys.exit(1)
    print(f"\n>>> ALL {len(TESTS)} TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)  # the tests make things fail on purpose
    asyncio.run(run_tests())
