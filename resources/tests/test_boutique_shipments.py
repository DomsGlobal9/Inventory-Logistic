"""A boutique's courier quotes and shipments, offline: an in-memory database and fake partners.
Nothing is booked, charged or sent anywhere.

    python resources/tests/test_boutique_shipments.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.boutique_app import models
from src.boutique_app.shipments import shipment_service
from src.core import db
from src.inventory_app.repository import utcnow
from src.logistics_app.schemas import ProviderResult, Quote
from src.main import app

API = "/api/v1"
ADDRESS = {"contact_name": "Jyoti", "phone": "9876543210", "email": "studio@lakshmi.example",
           "address": "Shop 12, Road No 3, Banjara Hills", "city": "Hyderabad", "state": "Telangana", "pincode": "500034"}
PARTNER_WORDS = ("shiprocket", "ithink", "warehouse", "provider", "partner_tracking", "label_url")
ORDER = {
    "customer": {"name": "Ananya Rao", "phone": "9123456780", "email": "ananya@example.com",
                 "address": "Flat 402, Lake View Apartments", "city": "Bengaluru", "state": "Karnataka", "pincode": "560038"},
    "items": [{"name": "Silk Saree", "quantity": 1, "price": 1, "hsn_code": "5007"}],
    "payment": "prepaid", "weight": 0.5, "length": 30, "breadth": 25, "height": 5,
}


class FakePartners:
    def __init__(self):
        self.booked, self.cancelled, self.pickups = [], [], []
        self.book_answer = None
        self.book_error = None
        self.follow = {"label_url": "https://labels.example/l.pdf", "problem": None, "pickup_requested": None}
        self.found = None
        self.readings = {}

    async def quotes(self, query):
        return {"quotes": [
            Quote(provider="ithink", courier_id="delhivery:surface", courier_name="Delhivery Surface", rate=62,
                  estimated_delivery_days=4, cod_available=False),
            Quote(provider="shiprocket", courier_id="10", courier_name="Bluedart Air", rate=80,
                  estimated_delivery_days=2, cod_available=True, recommended=True),
        ], "providers": [ProviderResult(provider="ithink", status="ok", quotes=1, duration_ms=5),
                         ProviderResult(provider="shiprocket", status="ok", quotes=1, duration_ms=5)]}

    async def book(self, request):
        self.booked.append(request)
        if self.book_error:
            raise self.book_error
        return self.book_answer or {
            "booked": True, "provider": request.provider, "order_number": request.order_number,
            "courier_id": request.courier_id, "courier_name": "Delhivery", "awb": f"AWB{len(self.booked)}",
            "provider_order_id": "5551" if request.provider == "shiprocket" else None,
            "shipment_id": "7771" if request.provider == "shiprocket" else None,
            "tracking_url": f"https://{request.provider}.example/track", "message": f"Booked with {request.provider}"}

    async def follow_up(self, provider, booking):
        return dict(self.follow)

    async def find(self, provider, order_number, since):
        return self.found

    async def cancel(self, provider, awb, provider_order_id):
        self.cancelled.append((provider, awb, provider_order_id))
        return True, "Cancelled at Shiprocket"

    async def request_pickup(self, shipment_id):
        self.pickups.append(shipment_id)
        return {"scheduled": True, "pickup_scheduled_date": "2026-11-12", "message": "Queued"}

    async def label_url(self, provider, awb, shipment_id):
        return "https://labels.example/new.pdf"

    async def download(self, url):
        return b"%PDF-1.4 label for " + url.encode()

    async def track(self, provider, awbs):
        return {awb: self.readings[awb] for awb in awbs if awb in self.readings}

    async def manifest_url(self, provider, awb, shipment_id):
        return "https://docs.example/manifest.pdf" if provider == "ithink" else None

    async def failed_delivery(self, provider, awb, action, reattempt_date, remark, phone, address):
        self.ndr = (awb, action, reattempt_date, remark, phone, address)
        return True, "accepted"

    async def change_address(self, provider_order_id, customer):
        self.address = (provider_order_id, customer)

    async def mark_paid(self, awb):
        self.paid = awb
        return "Order payment updated"

    async def remittance(self, day):
        return {"remittances": [{"remittance_id": "R1", "cod_generated": 3}],
                "shipments": [{"awb": self.remitted_awb, "amount": 1.0, "order_no": "x"},
                              {"awb": "NOT-OURS", "amount": 2.0, "order_no": "y"}]}


def no_partner_in(body):
    text = str(body).lower()
    assert not any(word in text for word in PARTNER_WORDS), f"a boutique answer names a partner: {body}"


async def run_tests():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    async with engine.begin() as conn:
        await conn.run_sync(db.metadata.create_all)
    fake = FakePartners()
    real, shipment_service.partners = shipment_service.partners, fake
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            # Two boutiques with ready pickups (recorded as registered: no partner is called).
            for bid, extra in (("7", {"shiprocket_location": "SCZ-1 Lakshmi", "ithink_warehouse_id": 901,
                                      "ithink_status": "approved"}),
                               ("9", {"shiprocket_location": "SCZ-2 Sarala"})):
                r = await c.post(f"{API}/staff/boutiques/{bid}/pickups/import", json={
                    **ADDRESS, "boutique_name": f"Boutique {bid}", "is_default": True, "by": "test", **extra})
                assert r.status_code == 201 and r.json()["status"] == "READY", r.text

            print("=== TEST 1: quotes come from the boutique's pickup, with no partner named ===")
            r = await c.get(f"{API}/boutiques/7/quotes", params={"delivery_postcode": "560038", "weight": 0.5})
            assert r.status_code == 200, r.text
            q = r.json()
            no_partner_in(q)
            assert q["pickup_postcode"] == "500034" and len(q["options"]) == 2
            cheap, fast = q["options"][0], q["options"][1]
            assert cheap["courier_name"] == "Delhivery Surface" and q["cheapest_quote_id"] == cheap["quote_id"]
            assert q["fastest_quote_id"] == fast["quote_id"]
            r = await c.get(f"{API}/boutiques/7/quotes", params={"delivery_postcode": "560038", "weight": 0.5, "cod": True})
            assert [o["courier_name"] for o in r.json()["options"]] == ["Bluedart Air"]  # no COD with the other
            cod_quote = r.json()["options"][0]["quote_id"]
            r = await c.get(f"{API}/boutiques/9/quotes", params={"delivery_postcode": "560038", "weight": 0.5})
            assert [o["courier_name"] for o in r.json()["options"]] == ["Bluedart Air"]  # only Shiprocket can collect there
            other_quote = r.json()["options"][0]["quote_id"]
            print("OK")

            print("\n=== TEST 2: booking names only the quote; the shipment is kept under the boutique ===")
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": cheap["quote_id"], "order_number": "B7-21"})
            assert r.status_code == 201, r.text
            s1 = r.json()
            no_partner_in(s1)
            assert s1["status"] == "BOOKED" and s1["awb"] == "AWB1" and s1["has_label"] and not s1["needs_pickup_request"]
            assert s1["message"] == "Booked." and s1["pickup_id"]
            req = fake.booked[-1]
            assert req.provider == "ithink" and req.courier_id == "delhivery:surface" and req.pickup.ithink_warehouse_id == 901
            staff = (await c.get(f"{API}/staff/shipments", params={"boutique_id": "7"})).json()
            assert staff["shipments"][0]["provider"] == "ithink" and staff["shipments"][0]["boutique_name"] == "Boutique 7"
            print("OK")

            print("\n=== TEST 3: the same order number is never sent twice; another boutique gets nothing ===")
            sent = len(fake.booked)
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": cheap["quote_id"], "order_number": "B7-21"})
            assert r.status_code == 409 and len(fake.booked) == sent
            assert (await c.post(f"{API}/boutiques/9/shipments", json={**ORDER, "quote_id": cheap["quote_id"],
                                                                        "order_number": "B9-1"})).status_code == 404
            assert (await c.get(f"{API}/boutiques/9/shipments/{s1['id']}")).status_code == 404
            assert (await c.post(f"{API}/boutiques/9/shipments/{s1['id']}/cancel")).status_code == 404
            assert (await c.get(f"{API}/boutiques/9/shipments")).json() == []
            print("OK")

            print("\n=== TEST 4: Shiprocket did not take the pickup request: the boutique can ask again ===")
            fake.follow = {"label_url": None, "problem": None, "pickup_requested": False}
            r = await c.post(f"{API}/boutiques/9/shipments", json={**ORDER, "quote_id": other_quote, "order_number": "B9-2"})
            s2 = r.json()
            assert s2["needs_pickup_request"] is True and "not been asked to collect" in s2["message"]
            r = await c.post(f"{API}/boutiques/9/shipments/{s2['id']}/pickup-request")
            assert r.status_code == 200 and r.json()["needs_pickup_request"] is False and fake.pickups == ["7771"]
            assert r.json()["pickup_scheduled_date"] == "2026-11-12"
            assert (await c.post(f"{API}/boutiques/7/shipments/{s1['id']}/pickup-request")).status_code == 409
            print("OK")

            print("\n=== TEST 5: a refusal is FAILED, with no partner in the message ===")
            fake.book_error = HTTPException(status_code=422, detail={"message": "Shiprocket: Pincode not serviceable"})
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": fast["quote_id"], "order_number": "B7-22"})
            assert r.status_code == 400, r.text
            detail = r.json()["detail"]
            assert detail["shipment"]["status"] == "FAILED" and "Pincode not serviceable" in detail["message"]
            no_partner_in(detail)
            print("OK")

            print("\n=== TEST 6: no answer: UNKNOWN, checked with the partner before booking again ===")
            fake.book_error = asyncio.TimeoutError()
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": cheap["quote_id"], "order_number": "B7-23"})
            assert r.status_code == 504 and r.json()["detail"]["shipment"]["status"] == "UNKNOWN"
            unknown_id = r.json()["detail"]["shipment"]["id"]
            fake.book_error = None
            assert (await c.post(f"{API}/boutiques/7/shipments/{unknown_id}/check")).status_code == 409  # too soon to say
            fake.found = {"awb": "AWB-FOUND", "courier_name": "Delhivery"}
            r = await c.post(f"{API}/boutiques/7/shipments/{unknown_id}/check")
            assert r.json()["status"] == "BOOKED" and r.json()["awb"] == "AWB-FOUND"
            # And one the partner never got:
            fake.book_error = asyncio.TimeoutError()
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": cheap["quote_id"], "order_number": "B7-24"})
            lost_id = r.json()["detail"]["shipment"]["id"]
            fake.book_error, fake.found = None, None
            async with engine.begin() as conn:
                await conn.execute(update(models.boutique_shipments).where(models.boutique_shipments.c.id == lost_id)
                                   .values(created_at=utcnow().replace(year=2020)))
            r = await c.post(f"{API}/boutiques/7/shipments/{lost_id}/check")
            assert r.json()["status"] == "FAILED" and "nothing was booked" in r.json()["message"]
            print("OK")

            print("\n=== TEST 7: the label comes through as a PDF, not a partner link ===")
            r = await c.get(f"{API}/boutiques/7/shipments/{s1['id']}/label")
            assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
            assert r.content.startswith(b"%PDF") and b"labels.example/l.pdf" in r.content  # the stored link was used
            assert (await c.get(f"{API}/boutiques/7/shipments/{lost_id}/label")).status_code == 409
            print("OK")

            print("\n=== TEST 8: tracking moves a parcel forward only ===")
            fake.readings = {"AWB1": {"text": "In Transit", "time": "2026-11-11 10:00:00", "location": "Hyderabad Hub",
                                      "remark": "Bag received", "expected": "2026-11-14"}}
            rows = (await c.post(f"{API}/boutiques/7/shipments/refresh", json={})).json()
            moved = next(s for s in rows if s["id"] == s1["id"])
            assert moved["status"] == "IN_TRANSIT" and moved["location"] == "Hyderabad Hub" and moved["expected_delivery"] == "2026-11-14"
            for text, expected in (("Pickup Scheduled", "IN_TRANSIT"), ("Delivered", "DELIVERED"), ("In Transit", "DELIVERED")):
                fake.readings["AWB1"]["text"] = text
                await c.post(f"{API}/boutiques/7/shipments/refresh", json={"ids": [s1["id"]]})
                assert (await c.get(f"{API}/boutiques/7/shipments/{s1['id']}")).json()["status"] == expected, text
            print("OK")

            print("\n=== TEST 9: cancelling ===")
            r = await c.post(f"{API}/boutiques/9/shipments/{s2['id']}/cancel")
            assert r.json()["status"] == "CANCELLED" and fake.cancelled[-1] == ("shiprocket", "AWB2", "5551")
            no_partner_in(r.json())
            assert (await c.post(f"{API}/boutiques/9/shipments/{s2['id']}/cancel")).status_code == 409
            assert (await c.post(f"{API}/boutiques/7/shipments/{s1['id']}/cancel")).status_code == 409  # delivered
            print("OK")

            print("\n=== TEST 10: an old courier option cannot be booked; COD needs a COD option ===")
            async with engine.begin() as conn:
                await conn.execute(update(models.boutique_quotes).where(models.boutique_quotes.c.quote_id == fast["quote_id"])
                                   .values(created_at=utcnow().replace(year=2020)))
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": fast["quote_id"], "order_number": "B7-30"})
            assert r.status_code == 409 and "expired" in r.json()["detail"]
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "payment": "cod", "quote_id": cheap["quote_id"],
                                                                    "order_number": "B7-31"})
            assert r.status_code == 409 and "cash on delivery" in r.json()["detail"]
            r = await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "payment": "cod", "quote_id": cod_quote,
                                                                    "order_number": "B7-32"})
            assert r.status_code == 201 and r.json()["cod_amount"] == 1
            sr_cod = r.json()
            print("OK")

            print("\n=== TEST 11: what each booking's courier can do is a yes/no, never a partner ===")
            q = (await c.get(f"{API}/boutiques/7/quotes", params={"delivery_postcode": "560038", "weight": 0.5})).json()
            ithink_quote = next(o for o in q["options"] if o["courier_name"] == "Delhivery Surface")["quote_id"]
            s3 = (await c.post(f"{API}/boutiques/7/shipments", json={**ORDER, "quote_id": ithink_quote,
                                                                      "order_number": "B7-40"})).json()
            assert s3["has_manifest"] and not s3["can_change_address"] and not s3["can_retry_delivery"]
            assert not s3["can_mark_paid"]  # prepaid already
            assert not sr_cod["has_manifest"] and sr_cod["can_change_address"] and not sr_cod["can_mark_paid"]
            no_partner_in(s3)
            print("OK")

            print("\n=== TEST 12: the handover sheet ===")
            r = await c.get(f"{API}/boutiques/7/shipments/{s3['id']}/manifest")
            assert r.status_code == 200 and r.content.startswith(b"%PDF") and b"manifest.pdf" in r.content
            r = await c.get(f"{API}/boutiques/7/shipments/{sr_cod['id']}/manifest")
            assert r.status_code == 409 and "label is enough" in r.json()["detail"]["message"]
            print("OK")

            print("\n=== TEST 13: a failed delivery: try again on a day, or send it back ===")
            async with engine.begin() as conn:
                await conn.execute(update(models.boutique_shipments).where(models.boutique_shipments.c.id == s3["id"])
                                   .values(status="FAILED_ATTEMPT"))
            assert (await c.get(f"{API}/boutiques/7/shipments/{s3['id']}")).json()["can_retry_delivery"] is True
            bad = await c.post(f"{API}/boutiques/7/shipments/{s3['id']}/failed-delivery",
                               json={"action": "reattempt", "reattempt_date": "2020-01-01"})
            assert bad.status_code == 422
            assert (await c.post(f"{API}/boutiques/7/shipments/{s3['id']}/failed-delivery",
                                 json={"action": "return"})).status_code == 422  # needs a reason
            tomorrow = (utcnow().date().toordinal() + 1)
            from datetime import date as _date
            day = _date.fromordinal(tomorrow).isoformat()
            r = await c.post(f"{API}/boutiques/7/shipments/{s3['id']}/failed-delivery",
                             json={"action": "reattempt", "reattempt_date": day, "phone": "9123456789"})
            assert r.status_code == 200 and day in r.json()["message"]
            assert fake.ndr[:2] == (s3["awb"], "reattempt") and fake.ndr[4] == "9123456789"
            r = await c.post(f"{API}/boutiques/9/shipments/{s3['id']}/failed-delivery",
                             json={"action": "return", "remark": "Customer refused"})
            assert r.status_code == 404  # another boutique's
            print("OK")

            print("\n=== TEST 14: a new delivery address before collection, same PIN code only ===")
            new_address = {**ORDER["customer"], "address": "Flat 12, Indiranagar 2nd Stage"}
            r = await c.put(f"{API}/boutiques/7/shipments/{sr_cod['id']}/delivery-address", json=new_address)
            assert r.status_code == 200 and fake.address[0] == "5551" and fake.address[1]["address"] == new_address["address"]
            r = await c.put(f"{API}/boutiques/7/shipments/{sr_cod['id']}/delivery-address",
                            json={**new_address, "pincode": "560001"})
            assert r.status_code == 409 and "book again" in r.json()["detail"]["message"]
            r = await c.put(f"{API}/boutiques/7/shipments/{s3['id']}/delivery-address", json=new_address)
            assert r.status_code == 409
            print("OK")

            print("\n=== TEST 15: the customer paid: stop collecting cash ===")
            async with engine.begin() as conn:
                await conn.execute(update(models.boutique_shipments).where(models.boutique_shipments.c.id == s3["id"])
                                   .values(payment="cod", cod_amount=1, status="IN_TRANSIT"))
            assert (await c.get(f"{API}/boutiques/7/shipments/{s3['id']}")).json()["can_mark_paid"] is True
            r = await c.post(f"{API}/boutiques/7/shipments/{s3['id']}/paid")
            assert r.status_code == 200 and r.json()["payment"] == "prepaid" and r.json()["cod_amount"] == 0
            assert fake.paid == s3["awb"]
            assert (await c.post(f"{API}/boutiques/7/shipments/{s3['id']}/paid")).status_code == 409  # already
            assert (await c.post(f"{API}/boutiques/7/shipments/{sr_cod['id']}/paid")).status_code == 409  # can't
            print("OK")

            print("\n=== TEST 16: a day's COD payout, matched to boutiques (staff) ===")
            fake.remitted_awb = sr_cod["awb"]
            r = await c.get(f"{API}/staff/remittances/2026-11-10")
            assert r.status_code == 200, r.text
            report = r.json()
            assert report["total_amount"] == 3.0 and len(report["unmatched"]) == 1
            assert report["boutiques"] == [{"boutique_id": "7", "boutique_name": "Boutique 7", "parcels": 1,
                                            "amount": 1.0, "expected": 1.0}]
            print("OK")
    finally:
        shipment_service.partners = real
        await engine.dispose()

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
