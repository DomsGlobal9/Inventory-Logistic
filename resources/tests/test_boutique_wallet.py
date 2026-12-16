"""Boutiques' shipping wallets, offline: a throw-away SQLite file, fake couriers and a fake Razorpay.
Nothing is booked, charged or paid anywhere.

    python resources/tests/test_boutique_wallet.py

(With LOGISTICS_API_KEYS set in .env, run it with that variable empty for this process, e.g.
`LOGISTICS_API_KEYS= python resources/tests/test_boutique_wallet.py`; .env itself is not read for keys here.)
"""
import asyncio
import hashlib
import hmac
import json
import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine
from src.boutique_app import models
from src.boutique_app.shipments import shipment_service
from src.config.env_config import settings
from src.core import db
from src.inventory_app.repository import utcnow
from src.main import app
from src.wallet_app import models as wallet_models
from src.wallet_app.razorpay_client import RazorpayError
from src.wallet_app.online import online_recharges
from test_boutique_shipments import ADDRESS, ORDER, FakePartners, no_partner_in

API = "/api/v1"
KEY_SECRET = "test_key_secret_for_offline_tests"
WEBHOOK_SECRET = "test_webhook_secret"


class FakeRazorpay:
    def __init__(self):
        self.orders, self.payments = {}, {}
        self.create_error = None

    async def create_order(self, keys, *, amount, currency, receipt, notes):
        if self.create_error:
            raise self.create_error
        assert keys.mode == "test" and keys.key_secret == KEY_SECRET  # only the test keys are ever used
        order_id = f"order_TEST{len(self.orders) + 1:06d}"
        self.orders[order_id] = {"id": order_id, "amount": amount, "currency": currency, "receipt": receipt, "notes": notes}
        return self.orders[order_id]

    def pay(self, order_id, status="captured", amount=None, fee=None, tax=None):
        """fee/tax in paise as Razorpay reports them (fee includes GST); None = not reported."""
        payment_id = f"pay_TEST{len(self.payments) + 1:06d}"
        self.payments[payment_id] = {"id": payment_id, "order_id": order_id, "currency": "INR", "status": status,
                                     "amount": self.orders[order_id]["amount"] if amount is None else amount,
                                     "fee": fee, "tax": tax, "created_at": len(self.payments) + 1}
        return self.payments[payment_id]

    async def fetch_payment(self, keys, payment_id):
        return self.payments[payment_id]

    async def order_payments(self, keys, order_id):
        return [p for p in self.payments.values() if p["order_id"] == order_id]

    async def refunds(self, keys, payment_id):
        return []


def checkout_signature(order_id, payment_id):
    return hmac.new(KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def webhook(event, payment):
    body = json.dumps({"event": event, "payload": {"payment": {"entity": payment}}}).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, signature


async def run_tests():
    folder = tempfile.mkdtemp(prefix="wallet-test-")
    engine = create_async_engine(f"sqlite+aiosqlite:///{Path(folder, 'wallet.sqlite3').as_posix()}",
                                 connect_args={"timeout": 15})
    db.use_engine(engine)
    async with engine.begin() as conn:
        await conn.run_sync(db.metadata.create_all)
    fake, rzp = FakePartners(), FakeRazorpay()
    real_partners, shipment_service.partners = shipment_service.partners, fake
    real_rzp, online_recharges.razorpay = online_recharges.razorpay, rzp
    saved = {k: getattr(settings, k) for k in ("RAZORPAY_ENVIRONMENT", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET",
                                               "RAZORPAY_PROD_KEY_ID", "RAZORPAY_PROD_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")}
    settings.RAZORPAY_ENVIRONMENT = "test"
    settings.RAZORPAY_TEST_KEY_ID = "rzp_test_offline"
    settings.RAZORPAY_TEST_KEY_SECRET = SecretStr(KEY_SECRET)
    settings.RAZORPAY_PROD_KEY_ID = "rzp_live_must_not_be_used"
    settings.RAZORPAY_PROD_KEY_SECRET = SecretStr("live-secret-must-not-be-used")
    settings.RAZORPAY_WEBHOOK_SECRET = SecretStr("")
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            async def wallet(bid="7"):
                r = await c.get(f"{API}/boutiques/{bid}/wallet")
                assert r.status_code == 200, r.text
                return r.json()

            async def quote(bid="7", cheapest=True):
                q = (await c.get(f"{API}/boutiques/{bid}/quotes", params={"delivery_postcode": "560038", "weight": 0.5})).json()
                return q, q["options"][0 if cheapest else -1]["quote_id"]

            async def book(number, bid="7", cheapest=True):
                _, quote_id = await quote(bid, cheapest)
                return await c.post(f"{API}/boutiques/{bid}/shipments", json={**ORDER, "quote_id": quote_id, "order_number": number})

            async def kinds(bid="7", number=None):
                rows = (await c.get(f"{API}/boutiques/{bid}/wallet/transactions")).json()
                return [r["kind"] for r in reversed(rows) if number is None or r["order_number"] == number]

            async def recharge(amount, bid="7"):
                r = await c.post(f"{API}/boutiques/{bid}/wallet/recharges", json={"amount": amount, "by": "test"})
                assert r.status_code == 201, r.text
                return r.json()

            async def verify(started, payment, bid="7", signature=None):
                order_id = started["checkout"]["order_id"]
                return await c.post(f"{API}/boutiques/{bid}/wallet/recharges/{started['recharge']['id']}/verify", json={
                    "razorpay_order_id": order_id, "razorpay_payment_id": payment["id"],
                    "razorpay_signature": signature or checkout_signature(order_id, payment["id"])})

            for bid, extra in (("7", {"shiprocket_location": "SCZ-1 Lakshmi", "ithink_warehouse_id": 901,
                                      "ithink_status": "approved"}),
                               ("9", {"shiprocket_location": "SCZ-2 Sarala"})):
                r = await c.post(f"{API}/staff/boutiques/{bid}/pickups/import", json={
                    **ADDRESS, "boutique_name": f"Boutique {bid}", "is_default": True, "by": "test", **extra})
                assert r.status_code == 201, r.text

            # This test is about exact amounts: no margin, GST or extra limit, and Razorpay's own smallest payment.
            # (What those do is in test_shipping_wallet.py.)
            r = await c.put(f"{API}/staff/money/settings", json={"margin_paise": 0, "gst_percent": 0, "auto_extra_limit_paise": 0,
                                                                 "min_recharge_paise": 100, "by": "test"})
            assert r.status_code == 200, r.text

            print("=== TEST 1: a wallet that is not enabled charges nothing: booking works as before ===")
            w = await wallet()
            assert w == {"boutique_id": "7", "enabled": False, "available": 0, "held": 0, "currency": "INR",
                         "recharge_enabled": True, "recharge_mode": "test", "recharge_message": None,
                         "extra_limit": 0, "can_spend": 0, "min_recharge": 1}, w
            q, _ = await quote()
            assert q["wallet_enabled"] is False and q["wallet_available"] is None
            r = await book("W-OFF-1")
            assert r.status_code == 201 and r.json()["status"] == "BOOKED", r.text
            assert await kinds() == [] and (await wallet())["available"] == 0
            assert (await c.get(f"{API}/boutiques/nobody/wallet")).status_code == 404
            print("OK")

            print("\n=== TEST 2: enabled with nothing in it: refused before anything is saved or sent ===")
            r = await c.put(f"{API}/staff/wallets/7/enabled", json={"enabled": True, "by": "staff@scaleezy"})
            assert r.status_code == 200 and r.json()["enabled"] is True
            q, _ = await quote()
            assert q["wallet_enabled"] is True and q["wallet_available"] == 0
            sent = len(fake.booked)
            r = await book("W-1")
            assert r.status_code == 402, r.text
            assert "₹62.00 needed" in r.json()["detail"] and "₹0.00 available" in r.json()["detail"]
            assert len(fake.booked) == sent and (await c.get(f"{API}/boutiques/7/shipments", params={"order_number": "W-1"})).json() == []
            assert await kinds() == []
            print("OK")

            print("\n=== TEST 3: a recharge through Checkout is credited once, whoever reports it ===")
            bad = await c.post(f"{API}/boutiques/7/wallet/recharges", json={"amount": 0.5})
            assert bad.status_code == 400 and "₹1." in bad.json()["detail"] and ".00" not in bad.json()["detail"]
            assert (await c.post(f"{API}/boutiques/7/wallet/recharges", json={"amount": 500.555})).status_code == 422
            started = await recharge(500)
            co = started["checkout"]
            assert co["key_id"] == "rzp_test_offline" and co["amount"] == 50000 and co["mode"] == "test"
            assert rzp.orders[co["order_id"]]["notes"]["boutique_id"] == "7"
            assert started["recharge"]["status"] == "CREATED" and started["recharge"]["amount"] == 500
            payment = rzp.pay(co["order_id"])
            r = await verify(started, payment, signature="0" * 64)
            assert r.status_code == 400 and "signature" in r.json()["detail"] and (await wallet())["available"] == 0
            r = await verify(started, payment, bid="9")
            assert r.status_code == 404  # another boutique's recharge
            r = await verify(started, payment)
            assert r.status_code == 200 and r.json()["status"] == "PAID" and r.json()["credited_via"] == "checkout", r.text
            assert (await verify(started, payment)).json()["status"] == "PAID"  # again: nothing more
            settings.RAZORPAY_WEBHOOK_SECRET = SecretStr(WEBHOOK_SECRET)
            body, sig = webhook("payment.captured", payment)
            r = await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig})
            assert r.status_code == 200 and r.json() == {"handled": True}
            w = await wallet()
            assert w["available"] == 500 and w["held"] == 0 and await kinds() == ["RECHARGE"]
            print("OK")

            print("\n=== TEST 4: a booking spends exactly the quoted rate (held, then captured) ===")
            r = await book("W-1")  # the number refused in test 2 was never used
            assert r.status_code == 201 and r.json()["status"] == "BOOKED", r.text
            booked = r.json()
            no_partner_in(booked)
            w = await wallet()
            assert w["available"] == 438 and w["held"] == 0, w
            assert await kinds(number="W-1") == ["HOLD", "CAPTURE"]
            rows = (await c.get(f"{API}/boutiques/7/wallet/transactions")).json()
            assert rows[0]["shipment_id"] == booked["id"] and rows[0]["available_after"] == 438
            no_partner_in(rows)
            print("OK")

            print("\n=== TEST 5: refused by the courier: the money goes back ===")
            fake.book_error = HTTPException(status_code=422, detail={"message": "Pincode not serviceable"})
            r = await book("W-2")
            assert r.status_code == 400 and r.json()["detail"]["shipment"]["status"] == "FAILED"
            fake.book_error = None
            assert (await wallet())["available"] == 438 and await kinds(number="W-2") == ["HOLD", "RELEASE"]
            print("OK")

            print("\n=== TEST 6: no answer: held until `check` finds out ===")
            fake.book_error = asyncio.TimeoutError()
            r = await book("W-3")
            assert r.status_code == 504
            unknown_id = r.json()["detail"]["shipment"]["id"]
            fake.book_error = None
            w = await wallet()
            assert w["available"] == 376 and w["held"] == 62
            fake.found = {"awb": "AWB-W3", "courier_name": "Delhivery"}
            r = await c.post(f"{API}/boutiques/7/shipments/{unknown_id}/check")
            assert r.json()["status"] == "BOOKED"
            w = await wallet()
            assert w["available"] == 376 and w["held"] == 0 and await kinds(number="W-3") == ["HOLD", "CAPTURE"]
            fake.found, fake.book_error = None, asyncio.TimeoutError()
            r = await book("W-4")
            lost_id = r.json()["detail"]["shipment"]["id"]
            fake.book_error = None
            async with engine.begin() as conn:
                await conn.execute(update(models.boutique_shipments).where(models.boutique_shipments.c.id == lost_id)
                                   .values(created_at=utcnow().replace(year=2020)))
            r = await c.post(f"{API}/boutiques/7/shipments/{lost_id}/check")
            assert r.json()["status"] == "FAILED"
            assert (await wallet())["available"] == 376 and await kinds(number="W-4") == ["HOLD", "RELEASE"]
            print("OK")

            print("\n=== TEST 7: cancelled before collection: refunded ===")
            r = await c.post(f"{API}/boutiques/7/shipments/{booked['id']}/cancel")
            assert r.status_code == 200 and r.json()["status"] == "CANCELLED", r.text
            assert (await wallet())["available"] == 438 and await kinds(number="W-1") == ["HOLD", "CAPTURE", "REFUND"]
            assert (await c.post(f"{API}/boutiques/7/shipments/{booked['id']}/cancel")).status_code == 409
            assert await kinds(number="W-1") == ["HOLD", "CAPTURE", "REFUND"]  # never twice
            print("OK")

            print("\n=== TEST 8: a used order number: refused, and the money held for it goes back ===")
            r = await book("W-3")
            assert r.status_code == 409 and "order number" in r.json()["detail"]
            w = await wallet()
            assert w["available"] == 438 and w["held"] == 0
            print("OK")

            print("\n=== TEST 9: two bookings at once with money for one: exactly one goes through ===")
            r = await c.post(f"{API}/staff/wallets/7/adjustments", json={"amount": -376, "reason": "Leave ₹62 for the test", "by": "staff"})
            assert r.status_code == 201 and r.json()["kind"] == "ADJUSTMENT" and r.json()["available_after"] == 62
            results = await asyncio.gather(book("W-5"), book("W-6"))
            assert sorted(r.status_code for r in results) == [201, 402], [r.text for r in results]
            w = await wallet()
            assert w["available"] == 0 and w["held"] == 0
            print("OK")

            print("\n=== TEST 10: staff adjustments: added or taken with a reason, below zero allowed ===")
            r = await c.post(f"{API}/staff/wallets/7/adjustments", json={"amount": -50, "reason": "Weight dispute W-5", "by": "staff"})
            assert r.status_code == 201 and r.json()["available_after"] == -50 and r.json()["by"] == "staff"
            assert (await c.post(f"{API}/staff/wallets/7/adjustments", json={"amount": 0, "reason": "zero", "by": "s"})).status_code == 422
            assert (await c.post(f"{API}/staff/wallets/7/adjustments", json={"amount": 5, "reason": "", "by": "s"})).status_code == 422
            r = await book("W-7")
            assert r.status_code == 402 and "-₹50.00 available" in r.json()["detail"]
            print("OK")

            print("\n=== TEST 11: the webhook: signed, ours only, credited once ===")
            settings.RAZORPAY_WEBHOOK_SECRET = SecretStr("")
            body, sig = webhook("payment.captured", {})
            assert (await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig})).status_code == 503
            settings.RAZORPAY_WEBHOOK_SECRET = SecretStr(WEBHOOK_SECRET)
            started = await recharge(150)
            payment = rzp.pay(started["checkout"]["order_id"])
            body, sig = webhook("order.paid", payment)
            assert (await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": "0" * 64})).status_code == 400
            r = await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig})
            assert r.status_code == 200 and r.json() == {"handled": True}
            recharges = (await c.get(f"{API}/boutiques/7/wallet/recharges")).json()
            assert recharges[0]["status"] == "PAID" and recharges[0]["credited_via"] == "webhook"
            assert (await wallet())["available"] == 100
            other = {"id": "pay_OTHER000001", "order_id": "order_NOTOURS00001", "amount": 999, "currency": "INR", "status": "captured"}
            body, sig = webhook("payment.captured", other)
            r = await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig})
            assert r.json() == {"handled": False} and (await wallet())["available"] == 100
            print("OK")

            print("\n=== TEST 12: a recharge nobody reported is found by asking Razorpay ===")
            started = await recharge(40)
            rid, order_id = started["recharge"]["id"], started["checkout"]["order_id"]
            r = await c.post(f"{API}/boutiques/7/wallet/recharges/{rid}/sync")
            assert r.json()["status"] == "CREATED" and r.json()["message"] == "No payment made yet."
            payment = rzp.pay(order_id, status="authorized")
            r = await c.post(f"{API}/boutiques/7/wallet/recharges/{rid}/sync")
            assert r.json()["status"] == "CREATED" and "not captured" in r.json()["message"]
            payment["status"] = "captured"
            async with engine.begin() as conn:  # old enough for the background check
                await conn.execute(update(wallet_models.razorpay_recharges).where(wallet_models.razorpay_recharges.c.id == rid)
                                   .values(created_at=utcnow() - timedelta(minutes=5)))
            assert await online_recharges.sync_waiting() == 1
            r = (await c.get(f"{API}/boutiques/7/wallet/recharges")).json()[0]
            assert r["status"] == "PAID" and r["credited_via"] == "sync" and (await wallet())["available"] == 140
            # A payment for the wrong amount is never credited.
            started = await recharge(10)
            rzp.pay(started["checkout"]["order_id"], amount=1)
            r = await c.post(f"{API}/boutiques/7/wallet/recharges/{started['recharge']['id']}/sync")
            assert r.json()["status"] == "CREATED" and "does not match" in r.json()["message"]
            assert (await wallet())["available"] == 140
            print("OK")

            print("\n=== TEST 13: Razorpay refusing, and missing or mixed-up keys, are clear answers ===")
            rzp.create_error = RazorpayError("Authentication failed", status=401)
            r = await c.post(f"{API}/boutiques/7/wallet/recharges", json={"amount": 100})
            assert r.status_code == 502 and "Authentication failed" in r.json()["detail"]
            assert (await c.get(f"{API}/boutiques/7/wallet/recharges")).json()[0]["status"] == "FAILED"
            rzp.create_error = None
            settings.RAZORPAY_ENVIRONMENT, good = "live", settings.RAZORPAY_PROD_KEY_ID
            for wrong in ("", "rzp_test_in_the_live_place"):
                settings.RAZORPAY_PROD_KEY_ID = wrong
                r = await c.post(f"{API}/boutiques/7/wallet/recharges", json={"amount": 100})
                assert r.status_code == 503 and "RAZORPAY_PROD_KEY_ID" in r.json()["detail"]
                w = await wallet()
                assert w["recharge_enabled"] is False and "RAZORPAY_PROD_KEY_ID" in w["recharge_message"]
            settings.RAZORPAY_PROD_KEY_ID = good
            settings.RAZORPAY_ENVIRONMENT = "test"
            settings.RAZORPAY_TEST_KEY_ID = ""
            r = await c.post(f"{API}/boutiques/7/wallet/recharges", json={"amount": 100})
            assert r.status_code == 503 and "RAZORPAY_TEST_KEY_ID" in r.json()["detail"]
            settings.RAZORPAY_TEST_KEY_ID = "rzp_test_offline"
            print("OK")

            print("\n=== TEST 14: staff list and the balance check ===")
            r = (await c.get(f"{API}/staff/wallets")).json()
            assert r["total"] == 2 and r["recharge_enabled"] is True
            by_id = {w["boutique_id"]: w for w in r["wallets"]}
            assert by_id["7"]["enabled"] and by_id["7"]["available"] == 140 and by_id["7"]["enabled_by"] == "staff@scaleezy"
            assert by_id["9"]["has_wallet"] is False and by_id["9"]["available"] == 0
            r = (await c.get(f"{API}/staff/wallets/check")).json()
            assert r["ok"] is True and r["problems"] == [], r
            async with engine.begin() as conn:
                await conn.execute(update(wallet_models.wallets).where(wallet_models.wallets.c.name == "Boutique 7")
                                   .values(balance_paise=wallet_models.wallets.c.balance_paise + 1))
            r = (await c.get(f"{API}/staff/wallets/check")).json()
            assert r["ok"] is False and r["problems"][0]["boutique_id"] == "7" and r["problems"][0]["actual"] == 140.01
            async with engine.begin() as conn:
                await conn.execute(update(wallet_models.wallets).where(wallet_models.wallets.c.name == "Boutique 7")
                                   .values(balance_paise=wallet_models.wallets.c.balance_paise - 1))
            print("OK")

            print("\n=== TEST 15: switched off again: bookings are not charged ===")
            await c.put(f"{API}/staff/wallets/7/enabled", json={"enabled": False, "by": "staff"})
            r = await book("W-8")
            assert r.status_code == 201 and (await wallet())["available"] == 140 and await kinds(number="W-8") == []
            assert (await c.get(f"{API}/staff/wallets/check")).json()["ok"] is True
            print("OK")

            print("\n=== TEST 16: Razorpay's fee stays with Razorpay: the wallet gets the rest ===")
            # ₹500 by net banking: 2% fee ₹10 + 18% GST ₹1.80, as Razorpay test mode reports it.
            started = await recharge(500)
            payment = rzp.pay(started["checkout"]["order_id"], fee=1180, tax=180)
            r = (await verify(started, payment)).json()
            assert r["status"] == "PAID" and r["amount"] == 500 and r["fee"] == 11.8 and r["tax"] == 1.8, r
            assert r["credited"] == 488.2 and r["message"] is None
            assert (await wallet())["available"] == 628.2  # 140 + 488.20
            row = (await c.get(f"{API}/boutiques/7/wallet/transactions")).json()[0]
            assert row["kind"] == "RECHARGE" and row["amount"] == 488.2 and row["available_change"] == 488.2
            assert "paid ₹500.00, Razorpay fee ₹11.80 incl. GST ₹1.80" in row["note"], row["note"]
            # The webhook's payment carries no fee: Razorpay is asked for it.
            started = await recharge(100)
            payment = rzp.pay(started["checkout"]["order_id"], fee=236, tax=36)
            body, sig = webhook("payment.captured", {**payment, "fee": None, "tax": None})
            assert (await c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig})).json()["handled"]
            r = (await c.get(f"{API}/boutiques/7/wallet/recharges")).json()[0]
            assert r["credited_via"] == "webhook" and r["fee"] == 2.36 and r["credited"] == 97.64, r
            # Never reported at all: the whole amount is added, and the recharge says why.
            started = await recharge(50)
            r = (await verify(started, rzp.pay(started["checkout"]["order_id"]))).json()
            assert r["fee"] is None and r["credited"] == 50 and "did not report its fee" in r["message"]
            assert (await wallet())["available"] == 775.84  # 628.20 + 97.64 + 50
            assert (await c.get(f"{API}/staff/wallets/check")).json()["ok"] is True
            print("OK")
    finally:
        shipment_service.partners = real_partners
        online_recharges.razorpay = real_rzp
        for key, value in saved.items():
            setattr(settings, key, value)
        await engine.dispose()
        shutil.rmtree(folder, ignore_errors=True)

    print("\n>>> ALL WALLET TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
