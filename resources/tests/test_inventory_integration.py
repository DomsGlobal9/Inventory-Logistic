"""ScaleEzy Inventory integration, offline: an in-memory database, a fake Inventory server and fake
partners. Nothing is booked, charged or sent anywhere.

    python resources/tests/test_inventory_integration.py

Set INVENTORY_TEST_DATABASE_URL=postgresql://... to run against a throwaway Postgres database
instead (its inventory_* tables are dropped and recreated).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")  # problems mention ₹; the Windows console defaults to cp1252

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from src.config.env_config import settings
from src.core import db
from src.inventory_app import partners
from src.inventory_app.inventory_client import InventoryHttpClient, InventoryTokenSigner
from src.inventory_app.models import parcels as parcels_table, updates as updates_table
from src.inventory_app.services import inventory_service
from src.logistics_app.schemas import ProviderResult, Quote
from src.main import app

SECRET = "test-shared-secret"
EVENTS = "/api/v1/inventory/events"


# ---------- fakes ----------

def rsa_keys():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return private, public


class FakeInventory:
    """Answers like Inventory and records every call."""

    def __init__(self):
        self.calls = []
        self.answers = []  # (status, body) to answer the next calls with; default 200 success

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append({"method": request.method, "path": request.url.raw_path.decode(), "body": body,
                           "token": request.headers.get("authorization", "").removeprefix("Bearer ")})
        if self.answers:
            code, payload = self.answers.pop(0)
            return httpx.Response(code, json=payload)
        if "/products/" in request.url.path and request.method == "GET" and not request.url.path.endswith("/search"):
            return httpx.Response(200, json={"success": True, "data": {"sku": request.url.path.rsplit("/", 1)[-1], "name": "Silk Saree"}})
        return httpx.Response(200, json={"success": True, "data": {}})


class FakeLogistics:
    def __init__(self, quotes):
        self.quotes, self.booked = quotes, []

    async def get_quotes(self, query):
        self.last_query = query
        return {"quotes": self.quotes, "providers": [ProviderResult(provider="shiprocket", status="ok", duration_ms=5)]}

    async def book(self, request):
        self.booked.append(request)
        return {"booked": True, "provider": request.provider, "order_number": request.order_number,
                "courier_id": request.courier_id, "courier_name": "Delhivery Surface", "awb": "1234567890",
                "provider_order_id": "555", "shipment_id": "777", "tracking_url": "https://shiprocket.co/tracking/1234567890",
                "message": "AWB assigned"}


def quote(provider, courier_id, rate, cod=True):
    return Quote(provider=provider, courier_id=courier_id, courier_name=f"{provider}-{courier_id}", rate=rate, cod_available=cod)


def parcel_event(event_id, parcel_id, **overrides):
    payload = {
        "parcel_id": parcel_id, "order_number": "SO-000123", "dispatch_number": f"DSP-{parcel_id}",
        "order_date": "2026-10-28T09:40:00.000Z", "channel": "ONLINE",
        "pickup": {"location_id": "84ab", "name": "Main Store", "address": "...", "phone": "..."},
        "customer": {"name": "Meena Iyer", "phone": "+919848011122", "email": "meena@example.com",
                     "address": {"text": "Flat 4, 12-3 Gandhi Road, Vijayawada 520001", "pincode": "520001"}},
        "payment": {"method": "COD", "cod_amount": 1},
        "items": [{"sku": "SAR-MAR-001", "name": "Silk Saree - Maroon", "units": 1, "selling_price": 1,
                   "discount": 0, "tax_rate": 5, "hsn_code": "5007"}],
        "sub_total": 1,
        "package": {"box": "Medium", "length_cm": 35, "breadth_cm": 30, "height_cm": 6, "weight_kg": 0.72},
        "packed_by": "Ravi", "packed_at": "2026-10-28T11:02:00.000Z",
    }
    payload.update(overrides)
    return {"id": event_id, "sequence": "1042", "kind": "parcel.ready", "occurredAt": "2026-10-28T11:02:00.000Z", "payload": payload}


def signed(body: dict, secret=SECRET, ts=None, style="hex"):
    raw = json.dumps(body).encode()
    ts = ts or str(int(time.time()))
    digest = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).digest()
    sig = {"hex": digest.hex(), "prefixed": "sha256=" + digest.hex(), "base64": base64.b64encode(digest).decode()}[style]
    return raw, {"x-inventory-timestamp": ts, "x-inventory-signature": sig, "x-inventory-delivery-id": "dlv-1",
                 "content-type": "application/json"}


def batch(*events, client_id="shop-1"):
    return {"module": "logistics", "clientId": client_id, "source": "inventory", "events": list(events)}


# ---------- tests ----------

async def run_tests():
    test_url = os.environ.get("INVENTORY_TEST_DATABASE_URL")
    if test_url:
        engine = db.build_engine(test_url)
        db.use_engine(engine)
        import src.inventory_app.models  # noqa: F401  (registers the tables)
        async with engine.begin() as conn:
            await conn.run_sync(db.metadata.drop_all)
        print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    else:
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        db.use_engine(engine)
    await db.create_tables()

    private, public = rsa_keys()
    fake_inventory = FakeInventory()
    real = (inventory_service.http, inventory_service.logistics, partners.after_booking, partners.track)
    inventory_service.http = InventoryHttpClient(signer=InventoryTokenSigner(private_key=private, key_id="test-1"),
                                                 base_url="https://inventory.test/api", transport=httpx.MockTransport(fake_inventory.handler))
    logistics = FakeLogistics([quote("ithink", "delhivery:surface", 40), quote("shiprocket", "10", 55),
                               quote("shiprocket", "12", 50, cod=False)])
    inventory_service.logistics = logistics

    async def fake_after_booking(provider, booking, request_pickup=True):
        return {"label_url": "https://labels.test/777.pdf", "problem": None}
    partners.after_booking = fake_after_booking
    old_secret = settings.INVENTORY_EVENTS_SECRET

    async def parcel(client, parcel_id):
        return (await client.get(f"/api/v1/inventory/parcels/{parcel_id}")).json()

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            print("=== TEST 1: signature checks ===")
            settings.INVENTORY_EVENTS_SECRET = SecretStr("")
            raw, headers = signed(batch(parcel_event("e0", "p0")))
            r = await client.post(EVENTS, content=raw, headers=headers)
            assert r.status_code == 503 and r.json()["success"] is False, r.text  # no secret: Inventory retries later
            settings.INVENTORY_EVENTS_SECRET = SecretStr(SECRET)
            r = await client.post(EVENTS, content=raw, headers={"content-type": "application/json"})
            assert r.status_code == 401, r.text
            raw, headers = signed(batch(parcel_event("e0", "p0")), secret="wrong")
            assert (await client.post(EVENTS, content=raw, headers=headers)).status_code == 401
            raw, headers = signed(batch(parcel_event("e0", "p0")), ts=str(int(time.time()) - 3600))
            assert (await client.post(EVENTS, content=raw, headers=headers)).status_code == 401  # too old
            for style in ("hex", "prefixed", "base64"):
                raw, headers = signed(batch(), style=style)
                r = await client.post(EVENTS, content=raw, headers=headers)
                assert r.status_code == 200, (style, r.text)
            raw, headers = signed(batch(), ts=str(int(time.time() * 1000)))  # milliseconds
            assert (await client.post(EVENTS, content=raw, headers=headers)).status_code == 200
            print("OK: no secret 503, unsigned / wrong / stale 401; hex, sha256=, base64, ms timestamps accepted")

            print("\n=== TEST 2: stored once, booked straight away; an unmapped store needs attention ===")
            raw, headers = signed(batch(parcel_event("e1", "p1"), {"id": "e2", "kind": "shop.note", "payload": {}}))
            r = await client.post(EVENTS, content=raw, headers=headers)
            assert r.status_code == 200 and r.json()["data"] == {"accepted": 2, "duplicates": 0, "parcels": ["p1"]}, r.text
            r = await client.post(EVENTS, content=raw, headers=headers)  # Inventory's retry of the same batch
            assert r.json()["data"] == {"accepted": 0, "duplicates": 2, "parcels": []}, r.text
            body = await parcel(client, "p1")
            assert body["state"] == "NEEDS_ATTENTION" and "Main Store" in body["problem"] and "84ab" in body["problem"], body
            assert logistics.booked == [] and fake_inventory.calls == []  # nothing booked, nothing to tell Inventory
            print("Problem:", body["problem"])

            print("\n=== TEST 3: map the store, book again: the cheapest courier the store can use ===")
            r = await client.put("/api/v1/inventory/shops/shop-1/pickups/84ab",
                                 json={"name": "Main Store", "postcode": "500001", "shiprocket_location": "Primary"})
            assert r.status_code == 200 and r.json()["shiprocket_location"] == "Primary", r.text
            r = await client.put("/api/v1/inventory/shops/shop-1/pickups/x", json={"postcode": "500001"})
            assert r.status_code == 400  # neither partner given
            r = await client.post("/api/v1/inventory/parcels/p1/book-again")
            body = r.json()
            assert r.status_code == 200 and body["state"] == "BOOKED", body
            req = logistics.booked[-1]
            # iThink (40) is cheaper but the store has no iThink warehouse; courier 12 (50) has no COD.
            assert req.provider == "shiprocket" and req.courier_id == "10", (req.provider, req.courier_id)
            assert req.customer.phone == "9848011122" and req.customer.email == "meena@example.com"
            assert req.customer.pincode == "520001" and req.customer.state == "Andhra Pradesh", req.customer
            assert req.payment == "cod" and req.discount == 0
            # The partner gets our own number: dispatch numbers start again in every shop, on one shared account.
            assert req.order_number.startswith("DSP-p1-") and len(req.order_number) == len("DSP-p1-") + 8
            assert req.weight == 0.72 and req.pickup.shiprocket_location == "Primary"
            assert body["awb"] == "1234567890" and body["label_url"] == "https://labels.test/777.pdf" and body["rate"] == 55
            call = fake_inventory.calls[-1]
            assert call["method"] == "POST" and call["path"] == "/api/shops/shop-1/parcels/p1/updates", call
            assert call["body"]["status"] == "BOOKED" and call["body"]["courier"] == "Delhivery Surface"
            assert call["body"]["awb"] == "1234567890" and call["body"]["label_url"] == "https://labels.test/777.pdf"
            assert call["body"]["tracking_url"].startswith("https://") and call["body"]["at"]
            assert body["pending_updates"] == 0
            r = await client.post("/api/v1/inventory/parcels/p1/book-again")
            assert r.status_code == 409  # already booked
            print(f"OK: booked with {req.provider} courier {req.courier_id}, BOOKED + label sent to Inventory")

            print("\n=== TEST 4: the token Inventory receives ===")
            claims = jwt.decode(call["token"], public, algorithms=["RS256"], audience="inventory")
            assert jwt.get_unverified_header(call["token"])["kid"] == "test-1"
            assert claims["iss"] == settings.INVENTORY_JWT_ISSUER and claims["scope"] == ["modules:logistics"]
            assert claims["clientId"] == "shop-1" and claims["exp"] - claims["iat"] == settings.INVENTORY_JWT_TTL_SECONDS
            print("OK: RS256, kid, iss, aud, scope, clientId, short expiry")

            print("\n=== TEST 5: parcels Inventory sent without something a partner needs ===")
            no_email = {"name": "Meena", "phone": "9848011122", "email": None,
                        "address": {"text": "Gandhi Road, Vijayawada 520001", "pincode": "520001"}}
            events = [
                parcel_event("e3", "p3", items=[{"sku": "SAR", "name": "Saree", "units": 1, "selling_price": 2499, "hsn_code": "5007"}]),
                parcel_event("e4", "p4", customer={**no_email, "email": "m@example.com",
                                                   "address": {"text": "Gandhi Road, Vijayawada", "pincode": None}}),
                parcel_event("e5", "p5", payment={"method": "COD", "cod_amount": 5}),
                parcel_event("e6", "p6", items=[{"sku": "SAR", "name": "Saree", "units": 1, "selling_price": 1, "hsn_code": None}]),
                parcel_event("e9", "p9", customer=no_email),
            ]
            raw, headers = signed(batch(*events))
            await client.post(EVENTS, content=raw, headers=headers)
            expected = {"p3": "test limit", "p4": "no PIN code", "p5": "more than this parcel", "p6": "HSN", "p9": "no customer email"}
            for parcel_id, words in expected.items():
                body = await parcel(client, parcel_id)
                assert body["state"] == "NEEDS_ATTENTION" and words in body["problem"], (parcel_id, body)
                print(f"{parcel_id}: {body['problem']}")

            print("\n=== TEST 6: an advance already paid becomes a discount; PIN read from the address ===")
            events = [parcel_event("e7", "p7", payment={"method": "COD", "cod_amount": 1},
                                   items=[{"sku": "A", "name": "Dupatta", "units": 2, "selling_price": 1, "hsn_code": "6214"}],
                                   customer={"name": "Ravi K", "phone": "09848011122", "email": "ravi@example.com",
                                             "address": {"text": "4 MG Road, Vijayawada 520001", "pincode": None}})]
            raw, headers = signed(batch(*events))
            await client.post(EVENTS, content=raw, headers=headers)
            body = await parcel(client, "p7")
            req = logistics.booked[-1]
            assert body["state"] == "BOOKED" and req.discount == 1 and req.total == 1 and req.customer.pincode == "520001", body
            assert req.customer.email == "ravi@example.com" and req.customer.phone == "9848011122"
            print("OK: booked on arrival; ₹2 of items, ₹1 still owed -> courier collects ₹1")

            print("\n=== TEST 7: updates to Inventory are retried in order; a refusal is not retried ===")
            now = datetime.now(timezone.utc)
            fake_inventory.answers = [(503, {"success": False, "message": "busy"})]
            await inventory_service._queue("p1", status="PICKED_UP", at=now)
            await inventory_service._queue("p1", status="IN_TRANSIT", at=now)
            sent_before = len(fake_inventory.calls)
            assert await inventory_service.send_due_updates() == 0  # 503; IN_TRANSIT waits behind PICKED_UP
            assert (await parcel(client, "p1"))["pending_updates"] == 2
            assert await inventory_service.send_due_updates() == 0  # not due yet
            async with engine.begin() as conn:
                await conn.execute(update(updates_table).values(next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
            assert await inventory_service.send_due_updates() == 1
            assert await inventory_service.send_due_updates() == 1
            statuses = [c["body"]["status"] for c in fake_inventory.calls[sent_before:]]
            assert statuses == ["PICKED_UP", "PICKED_UP", "IN_TRANSIT"], statuses
            fake_inventory.answers = [(400, {"success": False, "message": "at is in the future"})]
            await inventory_service._queue("p1", status="OUT_FOR_DELIVERY", at=now)
            await inventory_service.send_due_updates()
            body = await parcel(client, "p1")
            assert body["failed_updates"] == 1 and body["pending_updates"] == 0, body
            print("OK: 503 retried later and in order; 400 not retried")

            print("\n=== TEST 8: cash on delivery received -> cod_collected ===")
            r = await client.post("/api/v1/inventory/parcels/p1/cash", json={"amount": 1})
            sent = fake_inventory.calls[-1]["body"]
            assert r.status_code == 200 and sent["cod_collected"] == 1 and sent["status"] == "BOOKED", sent
            assert (await client.post("/api/v1/inventory/parcels/p3/cash", json={"amount": 1})).status_code == 409  # not booked
            assert (await client.post("/api/v1/inventory/parcels/p1/cash", json={"amount": 0})).status_code == 422
            print("OK: cash sent with the parcel's current status; refused for an unbooked parcel or ₹0")

            print("\n=== TEST 9: tracking turns partner wording into Inventory statuses ===")
            async def fake_track(provider, awbs):
                return {awb: {"text": "Out For Delivery", "time": "2026-10-30 10:15:00"} for awb in awbs}
            partners.track = fake_track
            result = await inventory_service.sync_tracking()
            assert result == {"checked": 2, "changed": 2}, result  # p1 and p7
            sent = fake_inventory.calls[-1]["body"]
            assert sent["status"] == "OUT_FOR_DELIVERY" and sent["at"].startswith("2026-10-30T04:45:00"), sent
            assert (await inventory_service.sync_tracking())["checked"] == 0  # just tracked: not due again yet
            cases = {
                "Delivered": "DELIVERED", "UNDELIVERED": "FAILED_ATTEMPT", "RTO Delivered": "RTO_DELIVERED",
                "RTO In Transit": "RTO_INITIATED", "In Transit": "IN_TRANSIT", "Picked Up": "PICKED_UP",
                "Pickup Scheduled": None, "Manifested": None, "Out for Pickup": None, "Canceled": "CANCELLED",
                "Shipment Lost": "LOST", "Reached at Destination Hub": "IN_TRANSIT", "OUT FOR DELIVERY": "OUT_FOR_DELIVERY",
                "Delivery Attempted - Customer not available": "FAILED_ATTEMPT",
            }
            for text, want in cases.items():
                assert partners.to_inventory_status(text) == want, (text, partners.to_inventory_status(text), want)

            async def delivered(provider, awbs):
                return {awb: {"text": "Delivered", "time": "2026-10-31 12:00:00"} for awb in awbs}
            partners.track = delivered
            async with engine.begin() as conn:
                await conn.execute(update(parcels_table).values(tracked_at=datetime.now(timezone.utc) - timedelta(hours=1)))
            await inventory_service.worker_round(track=True)  # the background loop's round
            assert (await parcel(client, "p7"))["status"] == "DELIVERED" and (await parcel(client, "p1"))["status"] == "DELIVERED"
            async with engine.begin() as conn:
                await conn.execute(update(parcels_table).values(tracked_at=datetime.now(timezone.utc) - timedelta(hours=1)))
            assert (await inventory_service.sync_tracking())["checked"] == 0  # delivered parcels are no longer tracked
            print(f"OK: {len(cases)} wordings mapped; worker round tracks booked parcels and stops at DELIVERED")

            print("\n=== TEST 10: products and shop switch (Inventory's API); removed extras are gone ===")
            r = await client.get("/api/v1/inventory/shops/shop-1/products/SAR%2F01", params={"location_id": "84ab"})
            assert r.status_code == 200 and r.json()["name"] == "Silk Saree", r.text
            assert fake_inventory.calls[-1]["path"] == "/api/shops/shop-1/products/SAR%2F01?location_id=84ab"
            fake_inventory.answers = [(404, {"success": False, "message": "Product not found", "sku": "NOPE"})]
            r = await client.get("/api/v1/inventory/shops/shop-1/products/NOPE")
            assert r.status_code == 404 and r.json()["detail"] == {"message": "Product not found", "sku": "NOPE"}, r.text
            fake_inventory.answers = [(200, {"success": True, "data": {"products": [], "not_found": ["A"]}})]
            r = await client.get("/api/v1/inventory/shops/shop-1/products", params={"skus": "A, B,A"})
            assert r.json()["not_found"] == ["A"] and "skus=A%2CB" in fake_inventory.calls[-1]["path"], fake_inventory.calls[-1]
            # Every product of the shop (section 2.2a): no `skus`, a page at a time.
            fake_inventory.answers = [(200, {"success": True, "data": {"products": [{"sku": "A1", "name": "Saree"}], "next_cursor": "A1"}})]
            r = await client.get("/api/v1/inventory/shops/shop-1/products")
            assert r.status_code == 200 and r.json()["next_cursor"] == "A1" and len(r.json()["products"]) == 1, r.text
            assert fake_inventory.calls[-1]["path"] == "/api/shops/shop-1/products?limit=100", fake_inventory.calls[-1]
            fake_inventory.answers = [(200, {"success": True, "data": {"products": [], "next_cursor": None}})]
            r = await client.get("/api/v1/inventory/shops/shop-1/products", params={
                "cursor": "A1", "limit": 20, "updated_since": "2026-11-01T00:00:00Z", "location_id": "84ab"})
            assert r.json() == {"products": [], "next_cursor": None}, r.text
            path = fake_inventory.calls[-1]["path"]
            assert "cursor=A1" in path and "limit=20" in path and "updated_since=2026-11-01T00%3A00%3A00Z" in path and "location_id=84ab" in path, path
            calls_before = len(fake_inventory.calls)
            assert (await client.get("/api/v1/inventory/shops/shop-1/products", params={"skus": ""})).status_code == 400
            assert (await client.get("/api/v1/inventory/shops/shop-1/products", params={"updated_since": "yesterday"})).status_code == 400
            assert (await client.get("/api/v1/inventory/shops/shop-1/products", params={"limit": 101})).status_code == 422
            assert len(fake_inventory.calls) == calls_before  # refused here, Inventory never asked
            fake_inventory.answers = [(403, {"success": False, "message": "token made for another shop"})]
            r = await client.get("/api/v1/inventory/shops/shop-1/products/search", params={"q": "saree"})
            assert r.status_code == 502 and "refused our service token" in r.json()["detail"]
            r = await client.put("/api/v1/inventory/shops/shop-2", json={"name": "Lakshmi Silks"})
            assert r.status_code == 200 and r.json()["enabled"] is True and fake_inventory.calls[-1]["method"] == "PUT"
            r = await client.delete("/api/v1/inventory/shops/shop-2")
            assert r.json()["enabled"] is False and fake_inventory.calls[-1]["path"] == "/api/shops/shop-2"
            for path in ("/api/v1/inventory/parcels/p1/book", "/api/v1/inventory/parcels/p1/status",
                         "/api/v1/inventory/parcels/p1/tracking", "/api/v1/inventory/updates/send"):
                assert (await client.post(path, json={})).status_code in (404, 405), path
            print("OK: SKU path-encoded, 404 passed through, 403 -> 502, shop on/off; extra endpoints removed")

            print("\n=== TEST 11: not set up -> clear errors ===")
            inventory_service.http = InventoryHttpClient(signer=InventoryTokenSigner(private_key="", key_id=""),
                                                         base_url="https://inventory.test/api",
                                                         transport=httpx.MockTransport(fake_inventory.handler))
            r = await client.get("/api/v1/inventory/shops/shop-1/products/SAR")
            assert r.status_code == 500 and "INVENTORY_JWT_PRIVATE_KEY" in r.json()["detail"], r.text
            print("OK:", r.json()["detail"])
    finally:
        inventory_service.http, inventory_service.logistics, partners.after_booking, partners.track = real
        settings.INVENTORY_EVENTS_SECRET = old_secret
        await db.close_engine()

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
