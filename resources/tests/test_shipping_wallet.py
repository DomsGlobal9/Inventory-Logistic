"""The shipping wallet and safe booking, offline: fake couriers, a fake Inventory, a throwaway database.
Nothing is booked, charged or sent anywhere. One test per case of PLAN-logistics.md, section 13.

    python resources/tests/test_shipping_wallet.py

Set WALLET_TEST_DATABASE_URL=postgresql://... to run on a throwaway Postgres database (its tables are
dropped and made again). The tests where things happen at the same moment run only there: that is
where real row locks are.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.boutique_app import models as boutique_models
from src.boutique_app.shipments import shipment_service
from src.config.env_config import settings
from src.config.security_config import security_config
from src.config.wallet_config import RazorpayKeys
from src.core import db
from src.inventory_app import partners
from src.inventory_app.booking import our_number
from src.inventory_app.booking_models import booking_attempts, parcel_bookings
from src.inventory_app.booking_repository import booking_repository
from src.inventory_app.inventory_client import InventoryHttpClient, InventoryTokenSigner
from src.inventory_app.models import parcels as parcels_table
from src.inventory_app.services import inventory_service
from src.logistics_app.schemas import ProviderResult, Quote
from src.main import app
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError
from src.wallet_app import nightly
from src.wallet_app.balances import partner_accounts
from src.wallet_app.booking_words import refused_for_balance
from src.wallet_app.ledger import ledger
from src.wallet_app.models import (
    cod_entries, price_quotes, razorpay_recharges, wallet_entries, wallet_holds, weight_charges,
)
from src.wallet_app.money import rupees, to_paise
from src.wallet_app import online as online_module
from src.wallet_app.online import online_recharges
from src.wallet_app.razorpay_client import RazorpayClient, RazorpayError
from test_inventory_integration import EVENTS, SECRET, FakeInventory, batch, parcel_event, rsa_keys, signed

API = "/api/v1"
MONEY = f"{API}/staff/money"
PARTNERS = ("shiprocket", "ithink")
now = lambda: datetime.now(timezone.utc)  # noqa: E731


# ================= Fakes =================

class FakeCouriers:
    """Both partners. `plan[provider]` says what each coming booking does; then it is "yes" again.
    It remembers every order it was sent, like a real partner, so a double booking shows."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.rates = {"shiprocket": 50, "ithink": 42}
        self.extra = {}          # more fields for a partner's quote
        self.more = []           # more quotes
        self.plan = {p: [] for p in PARTNERS}
        self.orders = {}         # our number -> {provider, awb, id, cancelled}
        self.asked, self.cancels, self.down = [], [], set()
        self.hidden = set()      # numbers the partner does not show yet
        self.cancel_fails = False
        self.bills, self.readings, self.remitted = {}, {}, []
        self.labels = True
        self.ndr, self.ndr_answer = None, (True, "ok")

    # ---- quotes and booking (the LogisticsService's place) ----

    async def get_quotes(self, query):
        quotes = [Quote(provider=p, courier_id="10" if p == "shiprocket" else "delhivery:surface",
                        courier_name="Blue Dart" if p == "shiprocket" else "Delhivery Surface", rate=r, estimated_delivery_days=3,
                        cod_available=True, **self.extra.get(p, {})) for p, r in self.rates.items()] + self.more
        return {"quotes": quotes, "providers": [
            ProviderResult(provider=p, status="ok" if p in self.rates else "timeout", duration_ms=1) for p in PARTNERS]}

    async def book(self, request):
        provider, number = request.provider, request.order_number
        assert number not in self.orders, f"the partner was sent {number} twice"
        self.asked.append((provider, number))
        does = self.plan[provider].pop(0) if self.plan[provider] else "yes"
        n = len(self.asked)
        order = {"provider": provider, "awb": f"AWB{n}", "id": str(5000 + n), "cancelled": False, "request": request}
        if does == "yes":
            self.orders[number] = order
            return {"booked": True, "provider": provider, "awb": order["awb"], "courier_name": "Blue Dart" if provider == "shiprocket" else "Delhivery",
                    "provider_order_id": order["id"] if provider == "shiprocket" else None, "shipment_id": "7" if provider == "shiprocket" else None,
                    "tracking_url": f"https://track.test/{order['awb']}", "message": "ok"}
        if does == "timeout_booked":       # it went through, but the answer was lost
            self.orders[number] = order
            raise asyncio.TimeoutError()
        if does == "timeout_lost":         # it never arrived
            raise asyncio.TimeoutError()
        if does == "timeout_no_courier":   # the order is there, the courier is not
            self.orders[number] = {**order, "awb": None}
            raise HTTPException(status_code=502, detail="Shiprocket returned HTTP 504")
        kind, message = does
        if kind == "no":
            raise HTTPException(status_code=400, detail={"message": message})
        if kind == "no_left":              # refused, and the order stays behind
            self.orders[number] = {**order, "awb": None}
            exc = HTTPException(status_code=422, detail={"message": message})
            exc.left_behind = {"provider_order_id": order["id"], "shipment_id": "7"}
            raise exc
        if kind == "not_booked":           # 200, but no courier
            self.orders[number] = {**order, "awb": None}
            return {"booked": False, "provider": provider, "provider_order_id": order["id"], "shipment_id": "7", "message": message}
        raise AssertionError(does)

    # ---- everything else (ShipmentPartners' place) ----

    quotes = get_quotes

    async def find(self, provider, number, since):
        if provider in self.down:
            raise HTTPException(status_code=502, detail=f"{provider} is down")
        order = self.orders.get(number)
        if not order or order["provider"] != provider or order["cancelled"] or number in self.hidden:
            return None
        return {"awb": order["awb"], "courier_name": "Blue Dart", "provider_order_id": order["id"] if provider == "shiprocket" else None, "shipment_id": "7"}

    async def cancel(self, provider, awb, provider_order_id):
        self.cancels.append((provider, awb, provider_order_id))
        if self.cancel_fails:
            return False, "Shiprocket says try later"
        for order in self.orders.values():
            if order["provider"] == provider and ((awb and order["awb"] == awb) or (provider_order_id and order["id"] == provider_order_id)):
                order["cancelled"] = True
        return True, "Cancelled"

    async def follow_up(self, provider, booking):
        return {"label_url": "https://labels.test/l.pdf", "problem": None, "pickup_requested": None}

    async def request_pickup(self, shipment_id):
        return {"scheduled": True, "pickup_scheduled_date": "2026-12-12", "message": "ok"}

    async def label_url(self, provider, awb, shipment_id):
        return "https://labels.test/new.pdf"

    async def manifest_url(self, provider, awb, shipment_id):
        return "https://docs.test/m.pdf"

    async def download(self, url):
        return b"%PDF " + url.encode()

    async def failed_delivery(self, provider, awb, action, day, remark, phone, address):
        self.ndr = (provider, awb, action)
        if isinstance(self.ndr_answer, Exception):
            raise self.ndr_answer
        return self.ndr_answer

    async def change_address(self, provider_order_id, customer):
        self.address = (provider_order_id, customer["address"])

    async def mark_paid(self, awb):
        self.paid = awb

    async def track(self, provider, awbs):
        return {awb: self.readings[awb] for awb in awbs if awb in self.readings}

    async def billed(self, provider, awbs, since, until):
        return dict(self.bills.get(provider, {}))

    async def remittance(self, day):
        return {"remittances": [], "shipments": self.remitted}

    def live(self, parcel_dispatch):
        """Orders with a courier that still stand, for one dispatch number."""
        return [n for n, o in self.orders.items() if n.startswith(parcel_dispatch + "-") and o["awb"] and not o["cancelled"]]


class World:
    """Everything one test needs: the app, the couriers, and short ways to set things up."""

    def __init__(self, client, couriers, inventory, engine):
        self.c, self.couriers, self.inventory, self.engine = client, couriers, inventory, engine
        self.n = 0

    async def get(self, path, **params):
        r = await self.c.get(API + path, params=params)
        assert r.status_code == 200, (path, r.status_code, r.text)
        return r.json()

    async def post(self, path, body=None, expect=(200, 201), method="POST"):
        r = await self.c.request(method, API + path, json=body if body is not None else {})
        ok = expect if isinstance(expect, tuple) else (expect,)
        assert r.status_code in ok, (path, r.status_code, r.text)
        return r.json()

    async def get_fails(self, path, code):
        r = await self.c.get(API + path)
        assert r.status_code == code, (path, r.status_code, r.text)
        assert "hiprocket" not in r.text and "ithink" not in r.text.lower(), r.text
        return str(r.json()["detail"])

    async def shop(self, balance=0, wallet=True, limit=None, both=True):
        """A shop with one store both partners collect from. `balance` in paise, given without a recharge."""
        self.n += 1
        shop = f"shop-{self.n}"
        await self.post(f"/inventory/shops/{shop}/pickups/84ab", {
            "name": "Main Store", "postcode": "500001", "shiprocket_location": "Primary", **({"ithink_warehouse_id": 94} if both else {})}, method="PUT")
        self.wallet_id = (await self.get(f"/inventory/shops/{shop}/wallet"))["wallet_id"]
        change = {"by": "test", "enforced": wallet}
        if limit is not None:
            change["extra_limit_paise"] = limit
        await self.post(f"/staff/money/wallets/{self.wallet_id}", change, method="PATCH")
        if balance:
            await self.correct(self.wallet_id, balance)
        return shop

    async def correct(self, wallet_id, amount):
        self.n += 1
        return await self.post(f"/staff/money/wallets/{wallet_id}/corrections", {"amount_paise": amount, "reason": "test money", "by": "test",
                                                                                 "request_id": f"request-{self.n:06d}"})

    async def recharge(self, wallet_id, amount, utr=None):
        self.n += 1
        return await self.post(f"/staff/money/wallets/{wallet_id}/recharges", {"amount_paise": amount, "utr": utr or f"UTR{self.n:09d}", "by": "Asha"})

    async def send(self, shop, *ids, cod=0, **more):
        """Inventory sends packed parcels; they are booked before this returns."""
        payment = {"method": "COD", "cod_amount": cod} if cod else {"method": "PREPAID", "cod_amount": 0}
        events = [parcel_event(f"e-{i}", i, payment=payment, dispatch_number="DSP-000001", **more) for i in ids]
        raw, headers = signed(batch(*events, client_id=shop))
        r = await self.c.post(EVENTS, content=raw, headers=headers)
        assert r.status_code == 200, r.text
        return await self.parcel(shop, ids[0])

    async def parcel(self, shop, parcel_id):
        body = await self.get(f"/inventory/shops/{shop}/parcels/{parcel_id}")
        text_ = str(body).lower()
        assert "shiprocket" not in text_ and "ithink" not in text_, f"the shop sees a partner: {body}"
        return body

    async def wallet(self, shop):
        w = await self.get(f"/inventory/shops/{shop}/wallet")
        return w["balance_paise"], w["held_paise"]

    async def kinds(self, shop):
        return [e["kind"] for e in reversed((await self.get(f"/inventory/shops/{shop}/wallet/entries"))["entries"])]

    async def sql(self, statement):
        async with self.engine.begin() as conn:
            return await conn.execute(statement)

    async def age_attempts(self, parcel_id, **by):
        """As if the last attempt had been made that long ago, and its next check is due."""
        when = now() - timedelta(**by)
        await self.sql(update(booking_attempts).where(booking_attempts.c.parcel_id == parcel_id).values(created_at=when))
        await self.check_now(parcel_id)

    async def check_now(self, parcel_id):
        await self.sql(update(parcel_bookings).where(parcel_bookings.c.parcel_id == parcel_id).values(check_at=now() - timedelta(seconds=1)))

    async def round(self):
        await inventory_service.worker_round(track=False)

    async def track(self, parcel_id, status_text):
        """The courier reports a status, and the worker reads it."""
        row = await inventory_service.repository.get_parcel(parcel_id)
        self.couriers.readings[row["awb"]] = {"text": status_text, "time": None}
        await self.sql(update(parcels_table).where(parcels_table.c.parcel_id == parcel_id).values(tracked_at=None))
        await inventory_service.sync_tracking()

    async def issues(self, kind):
        return await self.get("/staff/money/issues", kind=kind)

    def told(self, parcel_id):
        """The statuses Inventory was sent for this parcel."""
        return [c["body"]["status"] for c in self.inventory.calls if c["path"].endswith(f"/parcels/{parcel_id}/updates")]


TESTS, TOGETHER = [], []


def case(title):
    def add(fn):
        TESTS.append((title, fn))
        return fn
    return add


def together(title):
    """Needs a database with real row locks."""
    def add(fn):
        TOGETHER.append((title, fn))
        return fn
    return add


# ================= 13.10 The book =================

@case("money: whole paise, Indian commas")
async def _(w):
    assert [to_paise(x) for x in (62.35, "0.1", 1.005, 60, 19.99)] == [6235, 10, 101, 6000, 1999]
    assert [rupees(x) for x in (6000, 5950, -100, 12000000, 99900)] == ["₹60", "₹59.50", "-₹1", "₹1,20,000", "₹999"]


@case("a line in the book can never be changed or deleted, not even by us")
async def _(w):
    await w.shop(1000)
    for statement in (update(wallet_entries).values(amount_paise=1), delete(wallet_entries)):
        try:
            await w.sql(statement)
        except Exception as exc:
            assert "is a book" in str(exc), exc
        else:
            raise AssertionError("the database let the book be changed")


@case("recharge: asked by the shop, added only when staff confirm; with the first one comes the extra limit")
async def _(w):
    shop = await w.shop()
    page = f"/inventory/shops/{shop}/wallet"
    asked = await w.post(f"{page}/bank-recharges", {"amount_paise": 50000, "utr": "hdfc 1234-5678", "by": "Ravi"})
    assert asked["state"] == "PENDING" and asked["utr"] == "HDFC12345678" and await w.wallet(shop) == (0, 0)
    assert (await w.get(page))["extra_limit_paise"] == 0  # a new shop
    assert (await w.get("/staff/money/recharges", state="PENDING"))[-1]["id"] == asked["id"]
    await w.post(f"/staff/money/recharges/{asked['id']}/confirm", {"by": "Asha"})
    view = await w.get(page)
    assert view["balance_paise"] == 50000 and view["extra_limit_paise"] == 10000 and view["can_spend_paise"] == 60000
    r = await w.post(f"/staff/money/recharges/{asked['id']}/confirm", {"by": "Asha"}, expect=409)  # pressed twice
    assert "Asha" in r["detail"] and await w.wallet(shop) == (50000, 0)


@case("recharge: each UTR once, however it is typed and whoever types it; a rejected one can be typed again")
async def _(w):
    a, a_wallet = await w.shop(), w.wallet_id
    b = await w.shop()
    ask = {"amount_paise": 50000, "utr": "AXIS000777", "by": "Ravi"}
    first = await w.post(f"/inventory/shops/{a}/wallet/bank-recharges", ask)
    for shop, utr in ((a, "axis 000777"), (b, "AXIS-000-777")):
        r = await w.post(f"/inventory/shops/{shop}/wallet/bank-recharges", {**ask, "utr": utr}, expect=409)
        assert "already" in r["detail"]
    await w.post(f"/staff/money/wallets/{a_wallet}/recharges", {**ask, "by": "Asha"}, expect=409)  # staff too
    await w.post(f"/staff/money/recharges/{first['id']}/reject", {"by": "Asha", "reason": "No such payment"})
    again = await w.post(f"/inventory/shops/{a}/wallet/bank-recharges", ask)
    await w.post(f"/staff/money/recharges/{again['id']}/confirm", {"by": "Asha"})
    await w.post(f"/staff/money/recharges/{first['id']}/confirm", {"by": "Asha"}, expect=409)
    assert await w.wallet(a) == (50000, 0) and await w.wallet(b) == (0, 0)


@case("recharge: at least ₹500 from a shop; staff confirm what really arrived")
async def _(w):
    shop = await w.shop()
    r = await w.post(f"/inventory/shops/{shop}/wallet/bank-recharges", {"amount_paise": 49999, "utr": "SMALL0001", "by": "Ravi"}, expect=400)
    assert "₹500" in r["detail"]
    for bad in (0, -5, 2.5, 10 ** 12):
        await w.post(f"/inventory/shops/{shop}/wallet/bank-recharges", {"amount_paise": bad, "utr": "BAD000001", "by": "Ravi"}, expect=422)
    asked = await w.post(f"/inventory/shops/{shop}/wallet/bank-recharges", {"amount_paise": 500000, "utr": "REAL00001", "by": "Ravi"})
    await w.post(f"/staff/money/recharges/{asked['id']}/confirm", {"by": "Asha", "amount_paise": 50000})
    assert await w.wallet(shop) == (50000, 0)


@case("recharge taken back by the bank: the wallet goes below zero and the extra limit stops")
async def _(w):
    shop = await w.shop()
    done = await w.recharge(w.wallet_id, 50000)
    assert (await w.send(shop, "rev-1"))["state"] == "BOOKED"
    await w.post(f"/staff/money/recharges/{done['id']}/reverse", {"by": "Asha", "reason": "Chargeback"})
    view = await w.get(f"/inventory/shops/{shop}/wallet")
    assert view["balance_paise"] < 0 and view["extra_limit_paise"] == 0 and view["low"]
    assert (await w.send(shop, "rev-2"))["state"] == "WAITING_FOR_MONEY"
    await w.post(f"/staff/money/recharges/{done['id']}/reverse", {"by": "Asha", "reason": "Chargeback"}, expect=409)


@case("a typing mistake is put right with a second line that has a reason and a name; a double click does nothing")
async def _(w):
    shop = await w.shop()
    await w.recharge(w.wallet_id, 500000)
    fix = {"amount_paise": -450000, "reason": "Typed ₹5,000 for ₹500", "by": "Asha", "request_id": "fix-typing-1"}
    for _ in range(2):
        await w.post(f"/staff/money/wallets/{w.wallet_id}/corrections", fix)
    assert await w.wallet(shop) == (50000, 0) and await w.kinds(shop) == ["recharge", "correction"]
    await w.post(f"/staff/money/wallets/{w.wallet_id}/corrections", {**fix, "amount_paise": -100}, expect=409)
    for bad in ({**fix, "reason": ""}, {**fix, "by": ""}, {**fix, "amount_paise": 0}):
        await w.post(f"/staff/money/wallets/{w.wallet_id}/corrections", bad, expect=422)
    line = (await w.get(f"/staff/money/wallets/{w.wallet_id}/entries"))["entries"][0]
    assert line["reason"] == fix["reason"]


@case("the wrong shop was credited: moved with both lines or none")
async def _(w):
    a, a_id = await w.shop(), w.wallet_id
    await w.recharge(a_id, 50000)
    b, b_id = await w.shop(), w.wallet_id
    move = {"to_wallet_id": b_id, "amount_paise": 50000, "reason": "Wrong shop", "by": "Asha", "request_id": "move-0001"}
    for _ in range(2):
        await w.post(f"/staff/money/wallets/{a_id}/move", move)
    assert await w.wallet(a) == (0, 0) and await w.wallet(b) == (50000, 0)
    await w.post(f"/staff/money/wallets/{a_id}/move", {**move, "to_wallet_id": 999999, "request_id": "move-0002"}, expect=404)
    await w.post(f"/staff/money/wallets/{a_id}/move", {**move, "to_wallet_id": a_id, "request_id": "move-0003"}, expect=400)
    assert await w.wallet(a) == (0, 0)


# ================= Online recharges (Razorpay), in our way of testing =================

class FakeRazorpay:
    """Razorpay as their API answers; `pay` is the customer paying."""

    def __init__(self):
        self.orders, self.payments, self.down, self.given_back = {}, {}, False, []

    async def create_order(self, keys, *, amount, currency, receipt, notes):
        order = {"id": f"order_T{len(self.orders):08d}", "amount": amount, "notes": notes, "mode": keys.mode}
        self.orders[order["id"]] = order
        return order

    def pay(self, order_id, status="captured", fee=1180, tax=180, **more):
        payment = {"id": f"pay_T{len(self.payments):08d}", "order_id": order_id, "currency": "INR", "status": status,
                   "amount": self.orders[order_id]["amount"], "fee": fee, "tax": tax, "created_at": len(self.payments), **more}
        self.payments[payment["id"]] = payment
        return payment

    def refund(self, payment, amount):
        """Staff refund in Razorpay's dashboard. A part leaves the payment captured; all of it makes it refunded."""
        row = {"id": f"rfnd_T{len(self.given_back):08d}", "payment_id": payment["id"], "amount": amount, "status": "processed"}
        self.given_back.append(row)
        payment["amount_refunded"] = payment.get("amount_refunded", 0) + amount
        if payment["amount_refunded"] >= payment["amount"]:
            payment["status"] = "refunded"
        return row

    async def refunds(self, keys, payment_id):
        if self.down:
            raise RazorpayError("Razorpay could not be reached")
        return [r for r in self.given_back if r["payment_id"] == payment_id]

    async def fetch_payment(self, keys, payment_id):
        if self.down:
            raise RazorpayError("Razorpay could not be reached")
        return self.payments[payment_id]

    async def order_payments(self, keys, order_id):
        if self.down:
            raise RazorpayError("Razorpay could not be reached")
        return [p for p in self.payments.values() if p["order_id"] == order_id]


@asynccontextmanager
async def razorpay(mode="test"):
    fake, real = FakeRazorpay(), online_recharges.razorpay
    names = ("RAZORPAY_ENVIRONMENT", "RAZORPAY_TEST_KEY_ID", "RAZORPAY_TEST_KEY_SECRET", "RAZORPAY_PROD_KEY_ID", "RAZORPAY_PROD_KEY_SECRET",
             "RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_ALLOW_TEST_RECHARGES")
    saved = {n: getattr(settings, n) for n in names}
    online_recharges.razorpay = fake
    for name, value in zip(names, (mode, "rzp_test_abc", SecretStr("s-test"), "rzp_live_abc", SecretStr("s-live"), SecretStr("hook"), False)):
        setattr(settings, name, value)
    try:
        yield fake
    finally:
        online_recharges.razorpay = real
        for name, value in saved.items():
            setattr(settings, name, value)


async def start(w, page, amount=500):
    return await w.post(f"{page}/recharges", {"amount": amount, "by": "Ravi"})


def handback(started, payment, secret="s-test"):
    """What the browser posts after paying."""
    order_id = started["checkout"]["order_id"]
    return {"razorpay_order_id": order_id, "razorpay_payment_id": payment["id"],
            "razorpay_signature": hmac.new(secret.encode(), f"{order_id}|{payment['id']}".encode(), hashlib.sha256).hexdigest()}


async def hook(w, event, **entities):
    body = json.dumps({"event": event, "payload": {k: {"entity": v} for k, v in entities.items()}}).encode()
    r = await w.c.post(f"{API}/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": hmac.new(b"hook", body, hashlib.sha256).hexdigest()})
    assert r.status_code == 200, r.text
    return r.json()["handled"]


@case("a shop pays online: the wallet fills less Razorpay's fee, and the parcel that waited goes by itself")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        assert (await w.send(shop, "on-1"))["state"] == "WAITING_FOR_MONEY"
        page = f"/inventory/shops/{shop}/wallet"
        await w.post(f"{page}/recharges", {"amount": 499.99}, expect=400)  # below the smallest
        started = await start(w, page)
        assert started["checkout"]["amount"] == 50000 and started["recharge"]["client_id"] == shop and started["recharge"]["boutique_id"] is None
        payment = rzp.pay(started["checkout"]["order_id"])
        done = await w.post(f"{page}/recharges/{started['recharge']['id']}/verify", handback(started, payment))
        assert done["status"] == "PAID" and done["credited"] == 488.2 and done["fee"] == 11.8
        assert (await w.parcel(shop, "on-1"))["state"] == "BOOKED" and await w.wallet(shop) == (48820 - 6136, 0)
        assert (await w.get(page))["extra_limit_paise"] == 10000  # it counts as the first recharge
        assert (await w.get(f"{page}/bank-recharges"))[0]["method"] == "ONLINE"


@case("ScaleEzy pays Razorpay's fee when the setting says so")
async def _(w):
    await w.post("/staff/money/settings", {"razorpay_fee_paid_by": "scaleezy", "by": "Asha"}, method="PUT")
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        rzp.pay(started["checkout"]["order_id"])
        done = await w.post(f"{page}/recharges/{started['recharge']['id']}/sync")
        assert done["credited"] == 500 and done["fee"] == 11.8 and await w.wallet(shop) == (50000, 0)


@case("online: told three times by three ways, credited once; a forged or foreign handback adds nothing")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        rid, payment = started["recharge"]["id"], rzp.pay(started["checkout"]["order_id"])
        good = handback(started, payment)
        await w.post(f"{page}/recharges/{rid}/verify", {**good, "razorpay_signature": "0" * 64}, expect=400)
        other = await w.shop()
        await w.post(f"/inventory/shops/{other}/wallet/recharges/{rid}/verify", good, expect=404)
        assert await w.wallet(shop) == (0, 0)
        await hook(w, "payment.captured", payment=payment)
        await hook(w, "order.paid", payment=payment, order={"id": payment["order_id"]})
        await w.post(f"{page}/recharges/{rid}/verify", good)
        await w.post(f"{page}/recharges/{rid}/sync")
        assert await w.wallet(shop) == (48820, 0) and await w.kinds(shop) == ["recharge"]
        # Paid a second time by mistake: staff refund it, the wallet is not filled twice.
        await hook(w, "payment.captured", payment=rzp.pay(started["checkout"]["order_id"]))
        assert await w.wallet(shop) == (48820, 0) and len(await w.issues("razorpay-paid-twice")) == 1


@case("online: Razorpay is down when the browser reports back, and the browser is closed: the background check credits it")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment, rzp.down = rzp.pay(started["checkout"]["order_id"]), True
        r = await w.post(f"{page}/recharges/{started['recharge']['id']}/verify", handback(started, payment), expect=502)
        assert "filled by itself" in r["detail"]
        await w.sql(update(razorpay_recharges).values(created_at=now() - timedelta(minutes=2)))
        assert await online_recharges.sync_waiting() == 0
        rzp.down = False
        assert await online_recharges.sync_waiting() == 1 and await w.wallet(shop) == (48820, 0)


@case("online: the bank refuses, the person tries again in the same window and it works: added once")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        path = f"{page}/recharges/{started['recharge']['id']}"
        refused = rzp.pay(started["checkout"]["order_id"], status="failed", error_description="Declined by the bank.")
        await hook(w, "payment.failed", payment=refused)
        seen = await w.post(f"{path}/sync")
        assert seen["status"] == "CREATED" and seen["message"] == "The payment failed: Declined by the bank. Try again."
        assert await w.wallet(shop) == (0, 0)
        paid = rzp.pay(started["checkout"]["order_id"])
        assert (await w.post(f"{path}/verify", handback(started, paid)))["status"] == "PAID"
        await hook(w, "payment.failed", payment=refused)  # the old news arrives late
        assert await w.wallet(shop) == (48820, 0) and (await w.get(f"{page}/recharges"))[0]["status"] == "PAID"


@case("online: refunded at Razorpay, in parts and told twice: taken back once each, never more than went in")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        await hook(w, "payment.captured", payment=payment)
        part = {"id": "rfnd_1", "payment_id": payment["id"], "amount": 10000, "status": "processed"}
        for _ in range(2):
            assert await hook(w, "refund.processed", refund=part, payment=payment)
        assert await w.wallet(shop) == (38820, 0)
        await hook(w, "refund.processed", refund={**part, "id": "rfnd_2", "amount": 40000}, payment=payment)
        view = await w.get(page)
        assert view["balance_paise"] == 0 and view["extra_limit_paise"] == 0  # its only recharge is gone
        assert (await w.get(f"{page}/recharges"))[0]["taken_back"] == 488.2
        assert not await hook(w, "refund.processed", refund={**part, "id": "rfnd_9", "payment_id": "pay_NOTOURS1"})


@case("online: staff took a recharge back, then Razorpay reports the refund: taken once")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        await hook(w, "payment.captured", payment=payment)
        payin = (await w.get(f"{page}/bank-recharges"))[0]
        await w.post(f"/staff/money/recharges/{payin['id']}/reverse", {"by": "Asha", "reason": "Paid by mistake"})
        await hook(w, "refund.processed", refund={"id": "rfnd_3", "payment_id": payment["id"], "amount": 50000})
        assert await w.wallet(shop) == (0, 0)


@case("online: a disputed payment: staff are told; lost = taken back, won = nothing happens")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        paid = []
        for _ in range(2):
            started = await start(w, page)
            paid.append(rzp.pay(started["checkout"]["order_id"]))
            await hook(w, "payment.captured", payment=paid[-1])
            await hook(w, "payment.dispute.created", dispute={"id": f"disp_{len(paid)}", "payment_id": paid[-1]["id"], "amount": 50000})
        assert len(await w.issues("razorpay-dispute")) == 2 and await w.wallet(shop) == (2 * 48820, 0)
        await hook(w, "payment.dispute.won", dispute={"id": "disp_1", "payment_id": paid[0]["id"], "amount": 50000})
        await hook(w, "payment.dispute.lost", dispute={"id": "disp_2", "payment_id": paid[1]["id"], "amount": 50000, "amount_deducted": 50000})
        assert await w.issues("razorpay-dispute") == [] and await w.wallet(shop) == (48820, 0)


@case("the live server refuses test money; live keys work; a recharge is always asked about with its own keys")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        old = await start(w, page)  # begun in test mode
        security_config.production, security_config.api_keys = True, ["k" * 40]  # as on Render
        w.c.headers["X-API-Key"] = "k" * 40
        try:
            view = await w.get(page)
            assert view["recharge_enabled"] is False and "not real money" in view["recharge_message"]
            await w.post(f"{page}/recharges", {"amount": 500}, expect=503)
            settings.RAZORPAY_ENVIRONMENT = "live"
            started = await start(w, page)
            assert started["checkout"]["key_id"] == "rzp_live_abc" and rzp.orders[started["checkout"]["order_id"]]["mode"] == "live"
            await w.post(f"{page}/recharges/{started['recharge']['id']}/verify",
                         handback(started, rzp.pay(started["checkout"]["order_id"]), "s-live"))
            payment = rzp.pay(old["checkout"]["order_id"])
            await w.post(f"{page}/recharges/{old['recharge']['id']}/verify", handback(old, payment, "s-live"), expect=400)
            # Its test payment is real to Razorpay's test mode, and still no money here: by webhook, by check, by us.
            await hook(w, "payment.captured", payment=payment)
            await w.post(f"{page}/recharges/{old['recharge']['id']}/sync")
            await w.sql(update(razorpay_recharges).values(created_at=now() - timedelta(minutes=2)))
            assert await online_recharges.sync_waiting() == 0
            assert (await w.get(f"{page}/recharges"))[1]["status"] == "CREATED"
            assert await w.wallet(shop) == (48820, 0)
        finally:
            security_config.production, security_config.api_keys = False, []
            del w.c.headers["X-API-Key"]


# ---------- Every other way a payment can go ----------

async def paid(w, rzp, page, amount=500, **more):
    """One whole online payment, reported by the browser. Returns (recharge, payment)."""
    started = await start(w, page, amount)
    payment = rzp.pay(started["checkout"]["order_id"], **more)
    return await w.post(f"{page}/recharges/{started['recharge']['id']}/verify", handback(started, payment)), payment


@case("online: part of it is refunded before we had added it: only the rest stays, also when the refund is told again")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        back = rzp.refund(payment, 10000)
        assert not await hook(w, "refund.processed", refund=back, payment=payment)  # nothing here yet to take it from
        done = await w.post(f"{page}/recharges/{started['recharge']['id']}/sync")
        assert await w.wallet(shop) == (38820, 0) and done["status"] == "PAID" and done["taken_back"] == 100, done
        await hook(w, "refund.processed", refund=back, payment=payment)
        assert await w.wallet(shop) == (38820, 0)


@case("online: a refund Razorpay still calls pending: taken once it is done, also without its message; one that failed is never taken")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        slow, broken = rzp.refund(payment, 10000), rzp.refund(payment, 5000)
        slow["status"], broken["status"] = "pending", "pending"
        await w.post(f"{page}/recharges/{started['recharge']['id']}/sync")
        assert await w.wallet(shop) == (48820, 0)
        await online_recharges.sync_waiting()
        assert await w.wallet(shop) == (48820, 0)
        slow["status"], broken["status"] = "processed", "failed"
        for _ in range(2):
            await online_recharges.sync_waiting()
        assert await w.wallet(shop) == (38820, 0)
        await hook(w, "refund.failed", refund=broken, payment=payment)
        await hook(w, "refund.processed", refund=slow, payment=payment)
        assert await w.wallet(shop) == (38820, 0)


@case("online: all of it is refunded before we had added it: nothing is ever added")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        back = rzp.refund(payment, 50000)
        for _ in range(2):
            await hook(w, "refund.processed", refund=back, payment=payment)
            seen = await w.post(f"{page}/recharges/{started['recharge']['id']}/sync")
        assert seen["status"] != "PAID" and "refunded" in seen["message"] and await w.wallet(shop) == (0, 0), seen


@case("online: part refunded at Razorpay, then staff take the recharge back: only what is left is taken")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        _, payment = await paid(w, rzp, page)
        await hook(w, "refund.processed", refund=rzp.refund(payment, 10000), payment=payment)
        assert await w.wallet(shop) == (38820, 0)
        payin = (await w.get(f"{page}/bank-recharges"))[0]
        await w.post(f"/staff/money/recharges/{payin['id']}/reverse", {"by": "Asha", "reason": "The rest is sent back by hand"})
        assert await w.wallet(shop) == (0, 0)
        await hook(w, "refund.processed", refund=rzp.refund(payment, 40000), payment=payment)
        assert await w.wallet(shop) == (0, 0) and (await w.get(f"{page}/recharges"))[0]["taken_back"] == 488.2
        await w.post(f"/staff/money/recharges/{payin['id']}/reverse", {"by": "Asha", "reason": "Pressed again"}, expect=409)


@case("online: spent on parcels, then refunded: below zero, the next parcel waits, a new payment clears it and the parcel goes")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        _, payment = await paid(w, rzp, page)
        for i in range(3):
            assert (await w.send(shop, f"sp-{i}"))["state"] == "BOOKED"
        await hook(w, "refund.processed", refund=rzp.refund(payment, 50000), payment=payment)
        assert await w.wallet(shop) == (-3 * 6136, 0)
        assert (await w.send(shop, "sp-9"))["state"] == "WAITING_FOR_MONEY"
        await paid(w, rzp, page)
        assert (await w.parcel(shop, "sp-9"))["state"] == "BOOKED" and await w.wallet(shop) == (48820 - 4 * 6136, 0)


@case("online: the bank holds the payment first (authorized): nothing is added until Razorpay has really taken it")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        done, payment = await paid(w, rzp, page, status="authorized")
        assert done["status"] == "CREATED" and "not captured it yet" in done["message"] and await w.wallet(shop) == (0, 0)
        await hook(w, "payment.authorized", payment=payment)
        assert await w.wallet(shop) == (0, 0)
        payment["status"] = "captured"
        await hook(w, "payment.captured", payment=payment)
        assert await w.wallet(shop) == (48820, 0)


@case("online: paid three days late: our own check has stopped asking, the Check button and Razorpay's message still add it")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        slow = [await start(w, page) for _ in range(2)]
        payments = [rzp.pay(s["checkout"]["order_id"]) for s in slow]
        await w.sql(update(razorpay_recharges).values(created_at=now() - timedelta(days=3)))
        assert await online_recharges.sync_waiting() == 0 and await w.wallet(shop) == (0, 0)
        await w.post(f"{page}/recharges/{slow[0]['recharge']['id']}/sync")
        await hook(w, "payment.captured", payment=payments[1])
        assert await w.wallet(shop) == (2 * 48820, 0)


@case("online: our server stops in the middle of adding: nothing half done, and the next check adds it whole")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment, real = rzp.pay(started["checkout"]["order_id"]), online_module.wallet_service.add_online_payment

        async def stops(conn, *args):
            await real(conn, *args)
            raise RuntimeError("the server stopped here")
        online_module.wallet_service.add_online_payment = stops
        try:
            await online_recharges._settle(await online_recharges.get(started["recharge"]["id"]), payment, "webhook")
            raise AssertionError("it did not stop")
        except RuntimeError:
            pass
        finally:
            del online_module.wallet_service.add_online_payment
        assert await w.wallet(shop) == (0, 0) and await w.kinds(shop) == []
        assert (await w.get(f"{page}/recharges"))[0]["status"] == "CREATED" and await w.get(f"{page}/bank-recharges") == []
        await w.sql(update(razorpay_recharges).values(created_at=now() - timedelta(minutes=2)))
        assert await online_recharges.sync_waiting() == 1 and await w.wallet(shop) == (48820, 0)


@case("online: Recharge pressed twice: two payments can be made, each adds its own money; an unpaid one adds nothing")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        a, b, c = [await start(w, page, amount) for amount in (500, 700, 900)]
        assert len({s["checkout"]["order_id"] for s in (a, b, c)}) == 3
        one, two = rzp.pay(a["checkout"]["order_id"]), rzp.pay(b["checkout"]["order_id"])
        # The browser mixes them up: refused, nothing added. Then each with its own.
        await w.post(f"{page}/recharges/{b['recharge']['id']}/verify", handback(a, one), expect=400)
        assert await w.wallet(shop) == (0, 0)
        await w.post(f"{page}/recharges/{a['recharge']['id']}/verify", handback(a, one))
        await w.post(f"{page}/recharges/{b['recharge']['id']}/verify", handback(b, two))
        assert (await w.post(f"{page}/recharges/{c['recharge']['id']}/sync"))["message"] == "No payment made yet."
        assert await w.wallet(shop) == (48820 + 70000 - 1180, 0)


@case("online: amounts: too small, too big, negative, part of a paisa, words: refused; odd paise are kept exactly")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        for wrong in (0, -5, 500.001, 500000.01, "abc", None, "NaN", "Infinity", ""):
            await w.post(f"{page}/recharges", {"amount": wrong}, expect=422)
        await w.post(f"{page}/recharges", {"amount": 499.99}, expect=400)
        assert rzp.orders == {} and await w.get(f"{page}/recharges") == []
        await paid(w, rzp, page, "500.01", fee=1181, tax=181)
        assert await w.wallet(shop) == (50001 - 1181, 0)
        assert (await start(w, page, 500000))["checkout"]["amount"] == 50000000


@case("online: money added while the wallet is off stays, and is used once it is switched on")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop(wallet=False)
        page = f"/inventory/shops/{shop}/wallet"
        await paid(w, rzp, page)
        assert (await w.send(shop, "off-1"))["state"] == "BOOKED" and await w.wallet(shop) == (48820, 0)
        await w.post(f"/staff/money/wallets/{w.wallet_id}", {"by": "Asha", "enforced": True}, method="PATCH")
        assert (await w.send(shop, "off-2"))["state"] == "BOOKED" and await w.wallet(shop) == (48820 - 6136, 0)


@case("online: a shop and a boutique of one client share the money; after paying begins, the wallet cannot be swapped under it")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        shared, page = w.wallet_id, f"/inventory/shops/{shop}/wallet"
        bid = f"b-of-{shop}"
        await w.post(f"/staff/money/wallets/{shared}/owners", {"kind": "boutique", "owner_id": bid})
        done, _ = await paid(w, rzp, page)
        assert (await ledger.find(("boutique", bid)))["balance_paise"] == 48820
        other = await w.shop()
        started = await start(w, f"/inventory/shops/{other}/wallet")
        await w.post(f"/staff/money/wallets/{shared}/owners", {"kind": "shop", "owner_id": other}, expect=409)
        rzp.pay(started["checkout"]["order_id"])
        await w.post(f"/inventory/shops/{other}/wallet/recharges/{started['recharge']['id']}/sync")
        assert await w.wallet(other) == (48820, 0) and await w.wallet(shop) == (48820, 0)


@case("online: staff cannot confirm or refuse a payment Razorpay has settled, and its number typed in as a bank payment counts once")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        _, payment = await paid(w, rzp, page)
        payin = (await w.get(f"{page}/bank-recharges"))[0]
        await w.post(f"/staff/money/recharges/{payin['id']}/confirm", {"by": "Asha"}, expect=409)
        await w.post(f"/staff/money/recharges/{payin['id']}/reject", {"by": "Asha", "reason": "Not seen"}, expect=409)
        await w.post(f"{page}/bank-recharges", {"amount_paise": 50000, "utr": payment["id"], "method": "UPI", "by": "Ravi"}, expect=409)
        for number in ("pay_Nx81Kq02LmZ7aB", "PAY Nx81Kq02LmZ7aB"):  # also before Razorpay has told us, and typed by staff
            await w.post(f"/staff/money/wallets/{w.wallet_id}/recharges", {"amount_paise": 50000, "utr": number, "by": "Asha"}, expect=409)
        await w.recharge(w.wallet_id, 100, "PAYTM2612110042")  # a bank's own number that begins like it is fine
        await w.correct(w.wallet_id, -100)
        assert await w.wallet(shop) == (48820, 0)


@case("online: refunded and also lost in a dispute: never more out than went in")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop(balance=10000)
        page = f"/inventory/shops/{shop}/wallet"
        _, payment = await paid(w, rzp, page)
        await hook(w, "refund.processed", refund=rzp.refund(payment, 30000), payment=payment)
        lost = {"id": "disp_9", "payment_id": payment["id"], "amount": 50000, "amount_deducted": 50000}
        for _ in range(2):
            await hook(w, "payment.dispute.lost", dispute=lost)
        assert await w.wallet(shop) == (10000, 0)  # the shop's other money is not touched


@case("online: Razorpay does not say its fee, or says an impossible one: the wallet never gets more than was paid, nor less than nothing")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        done, _ = await paid(w, rzp, page, fee=None, tax=None)
        assert await w.wallet(shop) == (50000, 0) and "did not report its fee" in done["message"]
        await paid(w, rzp, page, fee=-700)
        assert await w.wallet(shop) == (100000, 0)
        await paid(w, rzp, page, fee=90000)
        assert await w.wallet(shop) == (100000, 0)


@case("online: messages to the webhook that are not a payment of ours, broken or empty: answered, nothing moves")
async def _(w):
    async with razorpay():
        shop = await w.shop()
        await start(w, f"/inventory/shops/{shop}/wallet")
        for raw in (b"", b"[]", b'"x"', b"{", b"{}", b'{"event":null}', b'{"event":"payment.captured"}', b'{"event":"payment.captured","payload":null}',
                    b'{"event":"payment.captured","payload":[]}', b'{"event":"payment.captured","payload":{"payment":"x"}}',
                    b'{"event":"refund.processed","payload":{"refund":{"entity":[]}}}', b'{"event":"payment.dispute.lost","payload":{"dispute":{}}}',
                    b'{"event":"payment.captured","payload":{"payment":{"entity":{"id":"pay_X","order_id":"order_NOTOURS","status":"captured"}}}}'):
            r = await w.c.post(f"{API}/razorpay/webhook", content=raw,
                               headers={"X-Razorpay-Signature": hmac.new(b"hook", raw, hashlib.sha256).hexdigest()})
            assert r.status_code == 400 or (r.status_code == 200 and r.json() == {"handled": False}), (raw, r.status_code, r.text)
            r = await w.c.post(f"{API}/razorpay/webhook", content=raw)  # not signed at all
            assert r.status_code == 400, (raw, r.status_code)
        assert await w.wallet(shop) == (0, 0)


@case("online: how we talk to Razorpay: keys, amounts, capture; refusals, timeouts and broken answers become clear words")
async def _(w):
    seen, answers = [], []

    def razorpay_server(request):
        seen.append(request)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    keys = RazorpayKeys(mode="test", key_id="rzp_test_abc", key_secret="s-test")
    client = RazorpayClient()
    client._client = httpx.AsyncClient(base_url="https://api.razorpay.com/v1", transport=httpx.MockTransport(razorpay_server))
    answers.append(httpx.Response(200, json={"id": "order_1", "status": "created"}))
    assert (await client.create_order(keys, amount=50000, currency="INR", receipt="SCZW-1", notes={"recharge_id": "1"}))["id"] == "order_1"
    sent = json.loads(seen[0].content)
    assert sent["amount"] == 50000 and sent["currency"] == "INR" and sent["payment_capture"] == 1 and seen[0].url.path == "/v1/orders"
    assert seen[0].headers["authorization"] == "Basic " + base64.b64encode(b"rzp_test_abc:s-test").decode()
    answers.append(httpx.Response(200, json={"entity": "collection", "count": 1, "items": [{"id": "rfnd_1", "amount": 100}]}))
    assert [r["id"] for r in await client.refunds(keys, "pay_1")] == ["rfnd_1"] and seen[-1].url.path == "/v1/payments/pay_1/refunds"
    for answer, status, words in (
            (httpx.Response(401, json={"error": {"code": "BAD_REQUEST_ERROR", "description": "Authentication failed"}}), 401, "Authentication failed"),
            (httpx.Response(502, text="<html>Bad gateway</html>"), 502, "HTTP 502"), (httpx.Response(429, json={"error": None}), 429, "HTTP 429"),
            (httpx.Response(200, text="not json"), 200, "could not be read"), (httpx.Response(200, json=["x"]), 200, "could not be read"),
            (httpx.ReadTimeout("slow"), None, "could not be reached"), (httpx.ConnectError("no line"), None, "could not be reached")):
        answers.append(answer)
        try:
            await client.fetch_payment(keys, "pay_1")
            raise AssertionError("no error for " + words)
        except RazorpayError as exc:
            assert exc.status == status and words in exc.message and "s-test" not in exc.message, (exc.status, exc.message)
    await client.close()


# ================= 13.2 - 13.4 Price, hold, charge =================
# Cheapest is ₹42: + ₹10 margin = ₹52, + 18% GST = ₹61.36. `exact` sets a price of exactly ₹60.

async def exact_60(w):
    """₹50 + ₹10 and no GST = the plan's ₹60 parcel."""
    await w.post("/staff/money/settings", {"gst_percent": 0, "by": "test"}, method="PUT")
    w.couriers.rates = {"shiprocket": 50, "ithink": 55}


@case("the normal case: price held, courier booked, price charged; the shop sees one price and no partner")
async def _(w):
    shop = await w.shop(50000)
    p = await w.send(shop, "n-1")
    assert p["state"] == "BOOKED" and p["price_paise"] == 6136 and p["paid"], p
    assert await w.wallet(shop) == (50000 - 6136, 0) and await w.kinds(shop) == ["correction", "hold", "charge"]
    assert w.couriers.asked[0][0] == "ithink" and w.told("n-1") == ["BOOKED"]
    staff = await w.get("/inventory/parcels/n-1")
    assert staff["cost_paise"] == 4200 and staff["price_paise"] == 6136 and staff["wallet_state"] == "CHARGED" and staff["rate"] == 42


@case("price ₹60, wallet ₹59, limit ₹100: booked, wallet -₹1; the next one leaves -₹61; the third waits for ₹21")
async def _(w):
    await exact_60(w)
    shop = await w.shop(5900, limit=10000)
    assert (await w.send(shop, "t-1"))["state"] == "BOOKED" and await w.wallet(shop) == (-100, 0)
    assert (await w.send(shop, "t-2"))["state"] == "BOOKED" and await w.wallet(shop) == (-6100, 0)
    p = await w.send(shop, "t-3")
    assert p["state"] == "WAITING_FOR_MONEY" and "₹21 " in p["message"], p
    assert await w.wallet(shop) == (-6100, 0) and len(w.couriers.asked) == 2 and w.told("t-3") == []
    await w.recharge(w.wallet_id, 50000)  # -61 + 500 - 60
    assert (await w.parcel(shop, "t-3"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6100 - 6000, 0)


@case("price ₹60, wallet ₹59, limit ₹0 (new shop): waits for ₹1")
async def _(w):
    await exact_60(w)
    shop = await w.shop(5900)
    p = await w.send(shop, "z-1")
    assert p["state"] == "WAITING_FOR_MONEY" and "Add ₹1 " in p["message"] and w.couriers.asked == []
    await w.correct(w.wallet_id, 100)
    assert (await w.parcel(shop, "z-1"))["state"] == "BOOKED" and await w.wallet(shop) == (0, 0)


@case("money arrives: waiting parcels go oldest first, and one too dear does not hold up a cheaper one behind it")
async def _(w):
    await exact_60(w)
    shop = await w.shop()
    w.couriers.rates = {"shiprocket": 190}
    await w.send(shop, "q-big")          # ₹200
    w.couriers.rates = {"shiprocket": 50}
    await w.send(shop, "q-1")            # ₹60
    await w.send(shop, "q-2")            # ₹60
    for n, parcel_id in enumerate(("q-big", "q-1", "q-2")):
        await w.sql(update(parcels_table).where(parcels_table.c.parcel_id == parcel_id).values(received_at=now() - timedelta(hours=3 - n)))
    await w.correct(w.wallet_id, 10000)  # ₹100: not the big one, then the first small one
    states = [(await w.parcel(shop, p))["state"] for p in ("q-big", "q-1", "q-2")]
    assert states == ["WAITING_FOR_MONEY", "BOOKED", "WAITING_FOR_MONEY"], states
    p = await w.parcel(shop, "q-2")
    assert "₹20 " in p["message"], p  # worked out from what is in the wallet now


@case("waited more than a day and the price went up: the new price is shown, and nothing is booked until the shop accepts")
async def _(w):
    await exact_60(w)
    shop = await w.shop()
    await w.send(shop, "d-1")
    await w.sql(update(parcel_bookings).where(parcel_bookings.c.parcel_id == "d-1").values(priced_at=now() - timedelta(hours=25)))
    w.couriers.rates = {"shiprocket": 70}
    await w.correct(w.wallet_id, 50000)
    p = await w.parcel(shop, "d-1")
    assert p["state"] == "WAITING_FOR_MONEY" and "₹80" in p["message"] and "₹60" in p["message"] and p["can"]["must_accept_price"], p
    await w.round()
    assert w.couriers.asked == [] and await w.wallet(shop) == (50000, 0)
    await w.post(f"/inventory/shops/{shop}/parcels/d-1/book-again", expect=409)
    p = await w.post(f"/inventory/shops/{shop}/parcels/d-1/accept-price")
    assert p["state"] == "BOOKED" and await w.wallet(shop) == (42000, 0)
    await w.post(f"/inventory/shops/{shop}/parcels/d-1/accept-price", expect=409)


@case("waited more than a day and the price fell: booked at the lower price, without asking")
async def _(w):
    await exact_60(w)
    shop = await w.shop()
    await w.send(shop, "f-1")
    await w.sql(update(parcel_bookings).where(parcel_bookings.c.parcel_id == "f-1").values(priced_at=now() - timedelta(hours=25)))
    w.couriers.rates = {"shiprocket": 40}
    await w.correct(w.wallet_id, 50000)
    assert (await w.parcel(shop, "f-1"))["state"] == "BOOKED" and await w.wallet(shop) == (45000, 0)


@case("waiting for money for 3 days: the owner is to be reminded; unpacking it frees everything")
async def _(w):
    shop = await w.shop()
    p = await w.send(shop, "r-1")
    assert not p["remind_owner"] and p["can"]["can_cancel"]
    await w.sql(update(parcel_bookings).where(parcel_bookings.c.parcel_id == "r-1").values(waiting_since=now() - timedelta(days=3, minutes=1)))
    await w.round()  # trying again does not start the clock anew
    assert (await w.parcel(shop, "r-1"))["remind_owner"]
    p = await w.post(f"/inventory/shops/{shop}/parcels/r-1/book-again")
    assert p["state"] == "WAITING_FOR_MONEY" and p["remind_owner"]  # nor does pressing the button
    p = await w.post(f"/inventory/shops/{shop}/parcels/r-1/cancel", {"by": "Ravi"})
    assert p["state"] == "CANCELLED" and w.told("r-1") == ["CANCELLED"]
    await w.correct(w.wallet_id, 50000)
    assert (await w.parcel(shop, "r-1"))["state"] == "CANCELLED" and w.couriers.asked == []


@case("the price shown at packing is the price charged, even if the partner's rate moves; another shop's price is not")
async def _(w):
    await exact_60(w)
    other = await w.shop(50000)
    ask = {"location_id": "84ab", "delivery_postcode": "520001", "weight": 0.7, "length": 35, "breadth": 30, "height": 6}
    foreign = await w.post(f"/inventory/shops/{other}/shipping-price", ask)
    shop = await w.shop(50000)
    shown = await w.post(f"/inventory/shops/{shop}/shipping-price", ask)
    assert shown["price_paise"] == 6000 and shown["enough"] and shown["return_price_paise"] == 5000 and shown["courier_name"] == "Blue Dart", shown
    assert "cost" not in str(shown) and "shiprocket" not in str(shown).lower()
    w.couriers.rates = {"shiprocket": 58}
    assert (await w.send(shop, "s-1", shipping_price_id=shown["price_id"]))["price_paise"] == 6000
    assert await w.wallet(shop) == (44000, 0)
    assert (await w.send(shop, "s-2", shipping_price_id=foreign["price_id"]))["price_paise"] == 6800
    await w.sql(update(price_quotes).values(created_at=now() - timedelta(minutes=31)))
    assert (await w.send(shop, "s-3", shipping_price_id=shown["price_id"]))["price_paise"] == 6800  # shown too long ago
    broke = await w.shop(5900)
    short = await w.post(f"/inventory/shops/{broke}/shipping-price", ask)
    assert not short["enough"] and short["short_by_paise"] == 900


@case("the margin changes: new parcels only, one shop can have its own, and a later start waits")
async def _(w):
    await exact_60(w)
    shop = await w.shop()
    await w.send(shop, "m-1")  # priced at ₹60, waiting
    await w.post("/staff/money/margins", {"margin_paise": 2000, "by": "Asha"})
    await w.post("/staff/money/margins", {"margin_paise": 9000, "by": "Asha", "starts_at": (now() + timedelta(days=1)).isoformat()})
    await w.correct(w.wallet_id, 100000)
    assert (await w.parcel(shop, "m-1"))["price_paise"] == 6000
    assert (await w.send(shop, "m-2"))["price_paise"] == 7000
    await w.post("/staff/money/margins", {"margin_paise": 500, "wallet_id": w.wallet_id, "by": "Asha"})
    assert (await w.send(shop, "m-3"))["price_paise"] == 5500


@case("GST: each courier partner by its own rule, on the price, the return and extra weight; iThink's rate has it, as it really answered")
async def _(w):
    from src.config.wallet_config import DEFAULTS
    assert DEFAULTS["ithink_rate_includes_gst"] is True and DEFAULTS["shiprocket_rate_includes_gst"] is False
    shop = await w.shop(200000)
    assert (await w.send(shop, "g-1"))["price_paise"] == 4200 + 1000 + 936
    await w.post("/staff/money/settings", {"ithink_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    # 11 Dec 2026, Hyderabad to Vijayawada. Prepaid: (117.25 + 7.5%) x 1.18 = 148.73. COD: (117.25 + 7.5% + 38) x 1.18 = 193.57.
    for parcel_id, cod, rate, fee, price in (("g-2", 0, 148.73, 0, 16053), ("g-3", 1, 193.57, 38, 20537)):
        w.couriers.rates = {"ithink": rate, "shiprocket": 247.22}
        w.couriers.extra = {"ithink": {"freight_charge": 117.25, "cod_charges": fee}, "shiprocket": {"freight_charge": 247.22, "rto_charges": 213}}
        p = await w.send(shop, parcel_id, cod=cod)
        assert p["price_paise"] == price and p["return_price_paise"] == 14873, p  # back costs what the way there did, without the COD fee
    _page, answer = await to_choose(w, shop, "g-4")
    blue = named(answer, "Blue Dart")
    assert blue["price_paise"] == 30352 and blue["return_price_paise"] == 25134, blue  # Shiprocket: GST is added, as before
    extra = {"cost_paise": 5000, "charged_kg": "2", "proof_url": "https://proof.test/1.jpg", "by": "Asha"}
    assert (await w.post("/staff/money/parcel/g-2/weight-charge", extra))["amount_paise"] == 5000  # iThink's bill has GST in it
    await w.post(f"{_page}/book", {"price_id": blue["price_id"], "by": "Ravi"})
    assert (await w.post("/staff/money/parcel/g-4/weight-charge", extra))["amount_paise"] == 5900
    await w.post("/staff/money/settings", {"shiprocket_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    blue = named((await to_choose(w, shop, "g-5"))[1], "Blue Dart")
    assert blue["price_paise"] == 24722 + 1180 and blue["return_price_paise"] == 21300, blue


@case("GST: the cheapest is the one that costs least after GST, in the list, in the price, when we pick, and for a boutique")
async def _(w):
    await w.post("/staff/money/settings", {"ithink_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    w.couriers.rates = {"shiprocket": 54, "ithink": 62}  # 54 + 18% = 63.72, so iThink's 62 is the cheaper one
    shop = await w.shop(200000)
    _page, answer = await to_choose(w, shop, "lo-1")
    assert [(o["courier_name"], o["price_paise"], o["cheapest"]) for o in answer["options"]] == [("Delhivery Surface", 7380, True), ("Blue Dart", 7552, False)], answer
    box = {"location_id": "84ab", "delivery_postcode": "520001", "weight": 0.7, "length": 35, "breadth": 30, "height": 6}
    assert (await w.post(f"/inventory/shops/{shop}/shipping-price", box))["price_paise"] == 7380
    p = await w.send(shop, "lo-2")
    assert p["state"] == "BOOKED" and p["price_paise"] == 7380 and w.couriers.asked[-1][0] == "ithink", p
    bid = await a_boutique(w, 50000)
    quotes = await w.get(f"/boutiques/{bid}/quotes", delivery_postcode="560038", weight=0.5)
    assert [o["rate"] for o in quotes["options"]] == [73.8, 75.52] and quotes["cheapest_quote_id"] == quotes["options"][0]["quote_id"], quotes
    # The same courier at both: the one that costs less is kept, not the one whose number is lower.
    w.couriers.rates = {"ithink": 62}
    w.couriers.more = [Quote(provider="shiprocket", courier_id="43", courier_name="Delhivery Surface", rate=58)]
    _page, answer = await to_choose(w, shop, "lo-3")
    assert [o["price_paise"] for o in answer["options"]] == [7380], answer
    await w.post(f"{_page}/book", {"price_id": answer["options"][0]["price_id"], "by": "Ravi"})
    assert w.couriers.asked[-1][0] == "ithink"


@case("GST: what we pay extra ourselves is counted with GST on both sides")
async def _(w):
    await w.post("/staff/money/settings", {"ithink_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    shop = await w.shop(200000)
    for n, (rate, state) in enumerate(((77, "BOOKED"), (79, "WAITING_FOR_SCALEEZY"))):  # 90.86 is 28.86 more than 62; 93.22 is 31.22 more
        w.couriers.rates = {"shiprocket": rate, "ithink": 62}
        w.couriers.plan["ithink"] = [("no", "Not serviceable")]
        p = await w.send(shop, f"ex-{n}")
        assert p["state"] == state and p["price_paise"] == 7380, p


@case("GST: a boutique gets the same rule, and an extra weight charge on its shipment too")
async def _(w):
    await w.post("/staff/money/settings", {"ithink_rate_includes_gst": True, "by": "Asha"}, method="PUT")
    w.couriers.rates = {"ithink": 148.73, "shiprocket": 247.22}
    bid = await a_boutique(w, 100000)
    found = await options(w, bid)
    assert found["Delhivery Surface"]["rate"] == 160.53 and found["Blue Dart"]["rate"] == 303.52, found
    for courier, number, amount in (("Delhivery Surface", "BQ-G1", 5000), ("Blue Dart", "BQ-G2", 5900)):
        await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": (await options(w, bid))[courier]["quote_id"], "order_number": number})
        charged = await w.post(f"/staff/money/shipment/{number}/weight-charge", {"cost_paise": 5000, "charged_kg": "2", "by": "Asha",
                                                                                "proof_url": "https://proof.test/1.jpg"})
        assert charged["amount_paise"] == amount, charged


@case("the same event twice: one hold, one charge, one courier")
async def _(w):
    shop = await w.shop(50000)
    for _ in range(3):
        await w.send(shop, "e-1")
    await w.round()
    assert len(w.couriers.asked) == 1 and await w.kinds(shop) == ["correction", "hold", "charge"]


@case("no courier serves the PIN: nothing held, nothing charged")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.rates = {}
    p = await w.send(shop, "nc-1")
    assert p["state"] == "NEEDS_ATTENTION" and "not answering" in p["message"], p  # both timed out
    assert await w.kinds(shop) == ["correction"]
    w.couriers.rates = {"ithink": 42}
    assert (await w.post(f"/inventory/shops/{shop}/parcels/nc-1/book-again"))["state"] == "BOOKED"


@case("a shop without a wallet books exactly as before, and its book stays empty")
async def _(w):
    shop = await w.shop(wallet=False)
    p = await w.send(shop, "old-1")
    assert p["state"] == "BOOKED" and not p["paid"] and p["price_paise"] is None and await w.kinds(shop) == []
    await w.post("/staff/money/settings", {"enabled": True, "by": "Asha"}, method="PUT")
    assert (await w.send(shop, "old-2"))["state"] == "BOOKED"  # its own switch says no
    await w.post(f"/staff/money/wallets/{w.wallet_id}", {"by": "Asha", "enforced": None}, method="PATCH")
    assert (await w.send(shop, "old-3"))["state"] == "WAITING_FOR_MONEY"  # now it follows everyone's


# ================= Safe booking: 13.5 and 13.6 "While booking" =================

@case("a clear no: the other partner is tried with the same hold, and we absorb up to ₹30")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = [("no", "Pincode not serviceable")]
    p = await w.send(shop, "no-1")
    assert p["state"] == "BOOKED" and [a[0] for a in w.couriers.asked] == ["ithink", "shiprocket"]
    assert await w.kinds(shop) == ["correction", "hold", "charge"] and await w.wallet(shop) == (50000 - 6136, 0)  # ₹42's price, not ₹50's


@case("both say no: the hold is released and the shop reads why, without a partner's name")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan = {"ithink": [("no", "iThink: invalid address")], "shiprocket": [("no", "Shiprocket: invalid address")]}
    p = await w.send(shop, "no-2")
    assert p["state"] == "NEEDS_ATTENTION" and "invalid address" in p["message"] and p["can"]["can_book_again"]
    assert await w.wallet(shop) == (50000, 0) and await w.kinds(shop) == ["correction", "hold", "release"]
    assert (await w.post(f"/inventory/shops/{shop}/parcels/no-2/book-again"))["state"] == "BOOKED"
    assert await w.wallet(shop) == (50000 - 6136, 0)


@case("Shiprocket makes the order but refuses the courier: that order is cancelled before the other partner is asked")
async def _(w):
    w.couriers.rates = {"shiprocket": 40, "ithink": 42}
    for n, refusal in enumerate((("no_left", "Courier not available"), ("not_booked", "Courier not available"))):
        shop = await w.shop(50000)
        w.couriers.plan["shiprocket"] = [refusal]
        w.couriers.cancels.clear()
        p = await w.send(shop, f"left-{n}")
        assert p["state"] == "BOOKED" and len(w.couriers.cancels) == 1 and w.couriers.cancels[0][0] == "shiprocket", (p, w.couriers.cancels)
        assert w.couriers.asked[-1][0] == "ithink"


@case("the leftover order cannot be cancelled: nobody else is asked until it is")
async def _(w):
    w.couriers.rates = {"shiprocket": 40, "ithink": 42}
    shop = await w.shop(50000)
    w.couriers.plan["shiprocket"], w.couriers.cancel_fails = [("no_left", "Courier not available")], True
    p = await w.send(shop, "stuck-1")
    assert p["state"] == "UNKNOWN" and "Checking" in p["message"] and len(w.couriers.asked) == 1
    assert (await w.wallet(shop))[1] > 0  # the money stays set aside
    w.couriers.cancel_fails = False
    await w.check_now("stuck-1")
    await w.round()
    assert (await w.parcel(shop, "stuck-1"))["state"] == "BOOKED" and [a[0] for a in w.couriers.asked] == ["shiprocket", "ithink"]


@case("a timeout that DID book: held, nobody else asked, found by our number, charged once")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = ["timeout_booked"]
    p = await w.send(shop, "tb-1")
    assert p["state"] == "UNKNOWN" and not p["can"]["can_book_again"] and not p["can"]["can_cancel"]
    assert await w.wallet(shop) == (50000, 6136) and len(w.couriers.asked) == 1
    await w.post(f"/inventory/shops/{shop}/parcels/tb-1/book-again", expect=409)
    await w.post("/inventory/parcels/tb-1/book-again", expect=409)
    await w.post(f"/inventory/shops/{shop}/parcels/tb-1/cancel", {"by": "Ravi"}, expect=409)
    await w.round()
    assert (await w.parcel(shop, "tb-1"))["state"] == "UNKNOWN"  # not time to ask yet
    await w.check_now("tb-1")
    await w.round()
    p = await w.parcel(shop, "tb-1")
    assert p["state"] == "BOOKED" and p["awb"] == "AWB1" and await w.wallet(shop) == (50000 - 6136, 0) and len(w.couriers.asked) == 1
    assert w.told("tb-1") == ["BOOKED"]


@case("money held for one parcel cannot pay for another")
async def _(w):
    shop = await w.shop(7000)  # enough for one
    w.couriers.plan["ithink"] = ["timeout_booked"]
    assert (await w.send(shop, "hm-1"))["state"] == "UNKNOWN" and await w.wallet(shop) == (7000, 6136)
    p = await w.send(shop, "hm-2")
    assert p["state"] == "WAITING_FOR_MONEY" and "₹52.72" in p["message"] and len(w.couriers.asked) == 1, p


@case("a timeout that did NOT book: believed only after 5 minutes, then sent again under a new number")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = ["timeout_lost"]
    await w.send(shop, "tl-1")
    await w.check_now("tl-1")
    await w.round()
    assert (await w.parcel(shop, "tl-1"))["state"] == "UNKNOWN" and len(w.couriers.asked) == 1  # too soon to believe it
    await w.age_attempts("tl-1", minutes=6)
    await w.round()
    assert (await w.parcel(shop, "tl-1"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6136, 0)
    numbers = [a[1] for a in w.couriers.asked]
    assert len(numbers) == 2 and len(set(numbers)) == 2


@case("a timeout with the order there but no courier: cancelled after 5 minutes, then booked again")
async def _(w):
    w.couriers.rates = {"shiprocket": 40}
    shop = await w.shop(50000)
    w.couriers.plan["shiprocket"] = ["timeout_no_courier"]
    await w.send(shop, "th-1")
    await w.check_now("th-1")
    await w.round()
    assert w.couriers.cancels == []  # the courier may still be on its way
    await w.age_attempts("th-1", minutes=6)
    await w.round()
    assert len(w.couriers.cancels) == 1 and (await w.parcel(shop, "th-1"))["state"] == "BOOKED"


@case("never arrives, three times: a person looks, and the money is free")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = ["timeout_lost"] * 5
    await w.send(shop, "l3-1")
    for _ in range(3):
        await w.age_attempts("l3-1", minutes=6)
        await w.round()
    p = await w.parcel(shop, "l3-1")
    assert p["state"] == "NEEDS_ATTENTION" and len(w.couriers.asked) == 3 and await w.wallet(shop) == (50000, 0), p


@case("the partner cannot be asked: we ask less and less often, and after an hour staff are told and can decide")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"], w.couriers.down = ["timeout_booked", "timeout_lost"], {"ithink"}
    await w.send(shop, "ud-1")
    waits = []
    for _ in range(3):
        await w.check_now("ud-1")
        await w.round()
        row = (await booking_repository.booking("ud-1"))
        waits.append((row["check_at"] - now()).total_seconds())
    assert waits[0] < waits[1] < waits[2] and await w.issues("booking-unclear") == []
    await w.age_attempts("ud-1", minutes=61)
    await w.round()
    assert len(await w.issues("booking-unclear")) == 1
    await w.post("/staff/money/parcels/ud-1/decide", {"booked": True, "by": "Asha"}, expect=422)  # needs the AWB
    body = await w.post("/staff/money/parcels/ud-1/decide", {"booked": True, "awb": "PANEL1", "courier_name": "Delhivery", "by": "Asha"})
    assert body["state"] == "BOOKED" and body["awb"] == "PANEL1" and await w.issues("booking-unclear") == []
    await w.post("/staff/money/parcels/ud-1/decide", {"booked": False, "by": "Asha"}, expect=409)
    await w.send(shop, "ud-2")  # and one that was not booked: goes out again
    body = await w.post("/staff/money/parcels/ud-2/decide", {"booked": False, "by": "Asha"})
    assert body["state"] == "BOOKED" and len(body["attempts"]) == 2


@case("the server stops in the middle of a booking: checked after the restart, never sent twice")
async def _(w):
    shop = await w.shop(50000)

    async def stop(parcel_id, partner_has_it):
        """The process dies while the partner is being asked."""
        real = w.couriers.book

        async def dies(request):
            if partner_has_it:
                await real(request)
            raise asyncio.CancelledError()
        w.couriers.book = dies
        raw = parcel_event(f"e-{parcel_id}", parcel_id, payment={"method": "PREPAID", "cod_amount": 0}, dispatch_number="DSP-000001")
        await inventory_service.repository.store_events(inventory_service.read_batch(json.dumps(batch(raw, client_id=shop)).encode()), "x")
        try:
            await inventory_service.book(parcel_id)
        except asyncio.CancelledError:
            pass
        w.couriers.book = real
        assert (await w.parcel(shop, parcel_id))["state"] == "BOOKING"
        await w.round()
        assert (await w.parcel(shop, parcel_id))["state"] == "BOOKING"  # it might still be running somewhere
        await w.sql(update(parcels_table).where(parcels_table.c.parcel_id == parcel_id).values(updated_at=now() - timedelta(minutes=6)))
        await w.sql(update(booking_attempts).where(booking_attempts.c.parcel_id == parcel_id).values(created_at=now() - timedelta(minutes=6)))
        await w.round()
        return await w.parcel(shop, parcel_id)

    assert (await stop("sv-1", True))["state"] == "BOOKED" and len(w.couriers.orders) == 1
    assert (await stop("sv-2", False))["state"] == "BOOKED" and len(w.couriers.orders) == 2
    assert await w.wallet(shop) == (50000 - 2 * 6136, 0)


@case("stopped after the partner said yes but before it was written down: finished, charged once")
async def _(w):
    shop = await w.shop(50000)
    real = inventory_service.booking._booked

    async def dies(*_):
        raise RuntimeError("the database went away")
    inventory_service.booking._booked = dies
    await w.send(shop, "aw-1")
    inventory_service.booking._booked = real
    assert (await w.parcel(shop, "aw-1"))["state"] == "BOOKING" and await w.wallet(shop) == (50000, 6136)
    await w.sql(update(parcels_table).where(parcels_table.c.parcel_id == "aw-1").values(updated_at=now() - timedelta(minutes=6)))
    await w.round()
    assert (await w.parcel(shop, "aw-1"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6136, 0) and len(w.couriers.asked) == 1


@case("a parcel cut off by the old version (no attempt saved): a person checks, it is not sent again")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "ov-1")
    await w.sql(delete(booking_attempts).where(booking_attempts.c.parcel_id == "ov-1"))
    await w.sql(delete(parcel_bookings).where(parcel_bookings.c.parcel_id == "ov-1"))
    await w.sql(update(parcels_table).where(parcels_table.c.parcel_id == "ov-1").values(state="BOOKING", updated_at=now() - timedelta(minutes=6)))
    await w.round()
    row = await w.get("/inventory/parcels/ov-1")
    assert row["state"] == "NEEDS_ATTENTION" and "partner's panel" in row["problem"] and len(w.couriers.asked) == 1
    assert "do not book it again" in (await w.parcel(shop, "ov-1"))["message"] and len(await w.issues("booking-unclear")) == 1


@case("two shops with the same dispatch number: each finds its own parcel, never the other's")
async def _(w):
    a, b = await w.shop(50000), None
    w.couriers.plan["ithink"] = ["yes", "timeout_lost"]
    first = await w.send(a, "same-a")
    b = await w.shop(50000)
    await w.send(b, "same-b")  # also DSP-000001; its booking never arrived
    await w.check_now("same-b")
    await w.round()
    assert (await w.parcel(b, "same-b"))["state"] == "UNKNOWN"  # did not take shop A's parcel for its own
    await w.age_attempts("same-b", minutes=6)
    await w.round()
    second = await w.parcel(b, "same-b")
    assert second["state"] == "BOOKED" and second["awb"] != first["awb"]
    number = our_number({"dispatch_number": "DSP/०१ 000001" * 9})
    assert len(number) <= 50 and number.isascii()


# ---------- 13.5 Our own account is empty ----------

@case("the partner's words for an empty account are recognised, and other refusals are not")
async def _(w):
    for words in ("Insufficient wallet balance", "Your wallet balance is low, please recharge your wallet", "low balance", "Balance is insufficient"):
        assert refused_for_balance(words), words
    for words in ("Pincode not serviceable", "Invalid phone number", "Weight must be below 5 kg", None):
        assert not refused_for_balance(words), words


@case("shop has money, our account with one partner is empty: the other books it, the shop pays its price")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = [("no", "Insufficient wallet balance")]
    assert (await w.send(shop, "oe-1"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6136, 0)


@case("our accounts are both empty: the parcel waits for us, the shop is not asked for money; our recharge sends it")
async def _(w):
    shop = await w.shop(50000)
    empty = ("no", "Insufficient wallet balance")
    w.couriers.plan = {"ithink": [empty], "shiprocket": [empty]}
    p = await w.send(shop, "ow-1")
    assert p["state"] == "WAITING_FOR_SCALEEZY" and "ScaleEzy is on it" in p["message"] and "₹" not in p["message"], p
    assert await w.wallet(shop) == (50000, 6136) and len(await w.issues("waiting-for-us")) == 1
    await w.round()
    assert len(w.couriers.asked) == 2  # nothing changed, so nobody is bothered again
    await w.post("/staff/money/accounts/ithink/recharge", {"amount_paise": 500000, "by": "Asha"})
    assert (await w.parcel(shop, "ow-1"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6136, 0)
    assert await w.issues("waiting-for-us") == []


@case("both are short, the shop and we: the shop's money first, then ours")
async def _(w):
    shop = await w.shop()
    empty = ("no", "low balance")
    w.couriers.plan = {"ithink": [empty], "shiprocket": [empty]}
    assert (await w.send(shop, "bs-1"))["state"] == "WAITING_FOR_MONEY" and w.couriers.asked == []
    await w.correct(w.wallet_id, 50000)
    assert (await w.parcel(shop, "bs-1"))["state"] == "WAITING_FOR_SCALEEZY"
    await w.post("/staff/money/accounts/shiprocket/recharge", {"amount_paise": 500000, "by": "Asha"})
    assert (await w.parcel(shop, "bs-1"))["state"] == "BOOKED"


@case("we cannot book it for a day: the shop's money is free again, and it still goes when we can")
async def _(w):
    shop = await w.shop(50000)
    empty = ("no", "low balance")
    w.couriers.plan = {"ithink": [empty], "shiprocket": [empty]}
    await w.send(shop, "day-1")
    await w.sql(update(parcel_bookings).where(parcel_bookings.c.parcel_id == "day-1").values(waiting_since=now() - timedelta(hours=25)))
    await w.round()
    p = await w.parcel(shop, "day-1")
    assert p["state"] == "WAITING_FOR_SCALEEZY" and "unpack" in p["message"] and await w.wallet(shop) == (50000, 0), p
    await w.round()
    assert await w.kinds(shop) == ["correction", "hold", "release"]
    await w.post("/staff/money/accounts/ithink/recharge", {"amount_paise": 500000, "by": "Asha"})
    assert (await w.parcel(shop, "day-1"))["state"] == "BOOKED" and await w.wallet(shop) == (50000 - 6136, 0)


@case("the only courier left costs more than we absorb: staff decide, and the shop still pays its price")
async def _(w):
    w.couriers.rates = {"ithink": 42, "shiprocket": 73}
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = [("no", "Pincode not serviceable")] * 2
    p = await w.send(shop, "cap-1")
    assert p["state"] == "WAITING_FOR_SCALEEZY" and len(w.couriers.asked) == 1
    assert "₹36.58" in (await w.issues("waiting-for-us"))[0]["message"]  # ₹31 and the GST on it: what it really costs us more
    body = await w.post("/staff/money/parcels/cap-1/approve-extra", {"by": "Asha"})
    assert body["state"] == "BOOKED" and body["rate"] == 73 and await w.wallet(shop) == (50000 - 6136, 0)
    # With GST: ₹49.56 against ₹79.56 is exactly ₹30 more, and absorbed; one paisa more is not.
    for parcel_id, rate, state in (("cap-2", 67.42, "BOOKED"), ("cap-3", 67.43, "WAITING_FOR_SCALEEZY")):
        w.couriers.rates = {"ithink": 42, "shiprocket": rate}
        w.couriers.plan["ithink"] = [("no", "Pincode not serviceable")]
        assert (await w.send(shop, parcel_id))["state"] == state, parcel_id


@case("Shiprocket itself said it is empty: it is not even asked; low balances warn staff, and the warning goes away")
async def _(w):
    async def read(provider):
        return 3000 if provider == "shiprocket" else None
    real, partner_accounts.read = partner_accounts.read, read
    try:
        w.couriers.rates = {"shiprocket": 40, "ithink": 42}
        shop = await w.shop(100000)
        await partner_accounts.read_all()
        assert (await w.send(shop, "ke-1"))["state"] == "BOOKED" and [a[0] for a in w.couriers.asked] == ["ithink"]
        await w.post("/staff/money/accounts/ithink/balance", {"balance_paise": 1000, "by": "Asha"})  # ₹42 in 7 days = ₹6 a day: 1.6 days
        rows = {r["account"]: r for r in await w.get("/staff/money/accounts")}
        assert rows["ithink"]["level"] == "low" and rows["ithink"]["spend_per_day_paise"] == 600, rows
        assert (await w.issues("partner-low"))[0]["severity"] == "warn"
        await w.post("/staff/money/accounts/ithink/balance", {"balance_paise": 500, "by": "Asha"})
        assert (await w.issues("partner-low"))[0]["severity"] == "urgent"
        await w.post("/staff/money/accounts/ithink/recharge", {"amount_paise": 500000, "by": "Asha"})
        assert [i for i in await w.issues("partner-low") if "iThink" in i["message"]] == []
        await w.send(shop, "ke-2")
        assert {r["account"]: r["balance_paise"] for r in await w.get("/staff/money/accounts")}["ithink"] == 500500 - 4200  # what we book is taken off
    finally:
        partner_accounts.read = real


@case("Shiprocket refuses our login: staff are told once, and the line closes when it works again")
async def _(w):
    async def refused(provider):
        if provider == "shiprocket":
            raise ShiprocketAPIError(403, "Invalid email and password combination")

    async def works(provider):
        return 100000 if provider == "shiprocket" else None
    real = partner_accounts.read
    try:
        partner_accounts.read = refused
        for _ in range(2):
            await partner_accounts.read_all()
        told = await w.issues("partner-login")
        assert len(told) == 1 and told[0]["severity"] == "urgent" and "Shiprocket refuses our login" in told[0]["message"], told
        partner_accounts.read = works
        await partner_accounts.read_all()
        assert await w.issues("partner-login") == []
    finally:
        partner_accounts.read = real


@case("the safety rule: our bank + partner balances against what the shops have")
async def _(w):
    await w.shop(50000)
    assert (await w.get("/staff/money/wallets"))["safety"]["covered"] is None  # nobody told us the balances
    for account, balance in (("shiprocket", 10000), ("ithink", 10000), ("bank", 29999)):
        await w.post(f"/staff/money/accounts/{account}/balance", {"balance_paise": balance, "by": "Asha"})
    safety = (await w.get("/staff/money/wallets"))["safety"]
    assert safety["shops_have_paise"] == 50000 and not safety["covered"] and safety["short_paise"] == 1, safety
    await w.post("/staff/money/accounts/bank/balance", {"balance_paise": 30000, "by": "Asha"})
    assert (await w.get("/staff/money/wallets"))["safety"]["covered"]


# ================= 13.6 After booking =================

@case("cancelled before pickup: the full price comes back, once; after pickup nothing does")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "c-1")
    for _ in range(2):  # pressed twice
        p = await w.post(f"/inventory/shops/{shop}/parcels/c-1/cancel", {"by": "Ravi"})
        assert p["status"] == "CANCELLED" and p["refunded_paise"] == 6136
    assert await w.wallet(shop) == (50000, 0) and len(w.couriers.cancels) == 1 and w.told("c-1") == ["BOOKED", "CANCELLED"]
    await w.send(shop, "c-2")
    await w.track("c-2", "Picked Up")
    r = await w.post(f"/inventory/shops/{shop}/parcels/c-2/cancel", {"by": "Ravi"}, expect=409)
    assert "courier has this parcel" in r["detail"] and len(w.couriers.cancels) == 1
    await w.track("c-2", "Cancelled")  # the partner cancelled it on the way
    assert await w.wallet(shop) == (50000 - 6136, 0) and len(await w.issues("cancelled-after-pickup")) == 1


@case("the partner does not confirm the cancel: nothing is given back; cancelled in the partner's panel: it is")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "cp-1")
    w.couriers.cancel_fails = True
    r = await w.post(f"/inventory/shops/{shop}/parcels/cp-1/cancel", {"by": "Ravi"}, expect=409)
    assert "shiprocket" not in r["detail"].lower() and await w.wallet(shop) == (50000 - 6136, 0)
    await w.track("cp-1", "Canceled")
    assert await w.wallet(shop) == (50000, 0)


@case("came back undelivered: the return charge is taken at the rate shown, even below the limit; new parcels wait")
async def _(w):
    w.couriers.extra = {"ithink": {"rto_charges": 30}}
    shop = await w.shop(6136)
    p = await w.send(shop, "rt-1")
    assert p["return_price_paise"] == 3540  # ₹30 + GST, shown beforehand
    for text_ in ("Undelivered", "RTO In Transit", "RTO Delivered"):
        await w.track("rt-1", text_)
    assert await w.wallet(shop) == (-3540, 0) and (await w.parcel(shop, "rt-1"))["status"] == "RTO_DELIVERED"
    p = await w.send(shop, "rt-2")
    assert p["state"] == "WAITING_FOR_MONEY" and "₹96.76" in p["message"], p
    assert [t["status"] for t in (await w.parcel(shop, "rt-1"))["timeline"]] == ["BOOKED", "FAILED_ATTEMPT", "RTO_INITIATED", "RTO_DELIVERED"]


@case("failed delivery: the shop answers either courier itself; staff hear only when the courier will not take it")
async def _(w):
    shop, day = await w.shop(100000), (date.today() + timedelta(days=1)).isoformat()
    for provider, parcel_id in (("shiprocket", "fd-1"), ("ithink", "fd-2")):
        w.couriers.rates = {provider: 40}
        answer = f"/inventory/shops/{shop}/parcels/{parcel_id}/failed-delivery"
        again = {"action": "reattempt", "reattempt_date": day, "by": "Ravi"}
        await w.send(shop, parcel_id)
        await w.track(parcel_id, "Undelivered")
        p = await w.parcel(shop, parcel_id)
        assert p["can"]["can_retry_delivery"] and await w.issues("delivery-failed") == [], p
        w.couriers.ndr_answer = (False, "NDR window closed")
        for _n in range(2):
            refused = await w.post(answer, again, expect=409)
        assert "NDR window closed" in str(refused) and "ScaleEzy" in str(refused), refused
        told = await w.issues("delivery-failed")
        assert len(told) == 1 and p["awb"] in told[0]["message"] and "NDR window closed" in told[0]["message"], told
        w.couriers.ndr_answer = RuntimeError("no answer")
        await w.post(answer, again, expect=502)
        assert len(await w.issues("delivery-failed")) == 1
        w.couriers.ndr_answer = (True, "ok")
        p = await w.post(answer, again)
        assert w.couriers.ndr == (provider, p["awb"], "reattempt") and await w.issues("delivery-failed") == []
        assert day in p["timeline"][-1]["note"], p["timeline"]
        w.couriers.ndr_answer = (False, "Not now")
        await w.post(answer, {"action": "return", "remark": "Refused", "by": "Ravi"}, expect=409)
        assert len(await w.issues("delivery-failed")) == 1
        await w.track(parcel_id, "Delivered")  # the courier moved it on: nothing left for staff
        assert await w.issues("delivery-failed") == []
        await w.post(answer, again, expect=409)
        w.couriers.ndr_answer = (True, "ok")


@case("lost: the shipping charge comes back, staff claim the goods, and the claim is owed to the shop")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "lo-1")
    await w.track("lo-1", "Shipment Lost")
    assert await w.wallet(shop) == (50000, 0) and len(await w.issues("claim")) == 1
    await w.post("/staff/money/parcel/lo-1/claim-paid", {"amount_paise": 150000, "by": "Asha"})
    await w.post("/staff/money/parcel/lo-1/claim-paid", {"amount_paise": 150000, "by": "Asha"}, expect=409)
    assert await w.issues("claim") == [] and (await w.get(f"/inventory/shops/{shop}/cod"))["to_pay_paise"] == 150000
    assert await w.wallet(shop) == (50000, 0)  # goods money never enters the wallet


@case("more weight: charged with the proof, disputed within 3 days, and refunded if we win")
async def _(w):
    shop = await w.shop(50000)
    charge = {"cost_paise": 2000, "charged_kg": "1.5", "packed_kg": "0.72", "proof_url": "https://proof.test/1.jpg", "by": "Asha"}
    await w.post("/staff/money/parcel/none/weight-charge", charge, expect=409)
    ids = {}
    for parcel_id in ("w-1", "w-2", "w-3"):
        await w.send(shop, parcel_id)
        ids[parcel_id] = (await w.post(f"/staff/money/parcel/{parcel_id}/weight-charge", charge))["id"]
    await w.post("/staff/money/parcel/w-1/weight-charge", charge, expect=409)  # once
    base = 50000 - 3 * (6136 + 2360)
    assert await w.wallet(shop) == (base, 0)
    page = f"/inventory/shops/{shop}/wallet/weight-charges"
    assert (await w.get(page))[0]["proof_url"] == charge["proof_url"]
    other = await w.shop()
    await w.post(f"/inventory/shops/{other}/wallet/weight-charges/{ids['w-1']}/dispute", {"note": "Not mine"}, expect=404)
    for parcel_id in ("w-1", "w-2"):
        await w.post(f"{page}/{ids[parcel_id]}/dispute", {"note": "It was a blouse"})
    assert len(await w.issues("weight-dispute")) == 2
    await w.post(f"/staff/money/weight-charges/{ids['w-1']}/decide", {"won": True, "by": "Asha"})
    await w.post(f"/staff/money/weight-charges/{ids['w-2']}/decide", {"won": False, "by": "Asha"})
    await w.post(f"/staff/money/weight-charges/{ids['w-1']}/decide", {"won": True, "by": "Asha"}, expect=409)
    assert await w.wallet(shop) == (base + 2360, 0) and await w.issues("weight-dispute") == []
    await w.sql(update(weight_charges).where(weight_charges.c.id == ids["w-3"]).values(dispute_until=now() - timedelta(seconds=1)))
    r = await w.post(f"{page}/{ids['w-3']}/dispute", {"note": "Too late"}, expect=409)
    assert "over" in r["detail"]


@case("a late charge on an empty wallet still lands; parcels already moving are never stopped")
async def _(w):
    shop = await w.shop(6136)
    await w.send(shop, "lc-1")
    await w.track("lc-1", "In Transit")
    await w.post("/staff/money/parcel/lc-1/weight-charge", {"cost_paise": 50000, "charged_kg": "9", "proof_url": "https://proof.test/2.jpg", "by": "Asha"})
    assert await w.wallet(shop) == (-59000, 0)
    await w.track("lc-1", "Delivered")
    assert (await w.parcel(shop, "lc-1"))["status"] == "DELIVERED"


@case("the partner gives the COD fee back: so do we, never more than was paid, and a double click once")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "rf-1")
    back = {"amount_paise": 2000, "reason": "COD fee returned", "by": "Asha", "request_id": "refund-001"}
    for _ in range(2):
        await w.post("/staff/money/parcel/rf-1/refund", back)
    assert await w.wallet(shop) == (50000 - 6136 + 2000, 0)
    await w.post("/staff/money/parcel/rf-1/refund", {**back, "amount_paise": 5000, "request_id": "refund-002"}, expect=409)
    await w.post(f"/inventory/shops/{shop}/parcels/rf-1/cancel", {"by": "Ravi"})
    assert await w.wallet(shop) == (50000, 0)  # the cancel gives back only the rest


# ================= A shop's own parcels =================

@case("another shop's parcel is not found, whatever is asked")
async def _(w):
    a = await w.shop(50000)
    await w.send(a, "own-1")
    b = await w.shop(50000)
    by = {"by": "Thief"}
    for method, path, body in (
            ("GET", "", None), ("GET", "/label", None), ("GET", "/manifest", None), ("POST", "/cancel", by), ("POST", "/paid", by), ("POST", "/book-again", {}),
            ("POST", "/accept-price", {}), ("POST", "/pickup-request", {}), ("POST", "/failed-delivery", {"action": "return", "remark": "x", **by})):
        r = await w.c.request(method, f"{API}/inventory/shops/{b}/parcels/own-1{path}", json=body)
        assert r.status_code == 404, (path, r.status_code, r.text)
    assert (await w.get(f"/inventory/shops/{b}/parcels"))["total"] == 0 and (await w.parcel(a, "own-1"))["status"] == "BOOKED"


@case("a parcel from before bookings were kept: the shop never reads what was written for our staff")
async def _(w):
    shop = await w.shop(50000)
    await w.sql(parcels_table.insert().values(
        parcel_id="old-1", client_id=shop, order_number="SO-000077", dispatch_number="DSP-000001", payload=parcel_event("e", "old-1")["payload"], state="NEEDS_ATTENTION",
        problem="Store 'Main' (store ID 84ab) is not linked to a partner pickup address yet. Map it on the Store mapping page, then book again",
        received_at=now(), updated_at=now()))
    p = await w.parcel(shop, "old-1")
    assert p["message"] == "This parcel is not booked yet. Book it again, or ask ScaleEzy for help." and p["can"]["can_book_again"], p
    assert (await w.post(f"/inventory/shops/{shop}/parcels/old-1/book-again"))["state"] == "BOOKED"


@case("label, handover sheet, pickup again, address, paid, failed delivery: each only when the courier can")
async def _(w):
    shop = await w.shop(100000)
    page = f"/inventory/shops/{shop}/parcels"
    await w.send(shop, "it-1", cod=1)                      # iThink
    w.couriers.rates = {"shiprocket": 42}
    await w.send(shop, "sr-1", cod=1)                      # Shiprocket
    can_it, can_sr = (await w.parcel(shop, "it-1"))["can"], (await w.parcel(shop, "sr-1"))["can"]
    assert can_it["has_manifest"] and can_it["can_mark_paid"] and not can_it["can_request_pickup"] and not can_it["can_change_address"]
    assert can_sr["can_request_pickup"] and can_sr["can_change_address"] and not can_sr["has_manifest"] and not can_sr["can_mark_paid"]
    for path, good in (("it-1/label", True), ("sr-1/label", True), ("it-1/manifest", True), ("sr-1/manifest", False)):
        r = await w.c.get(f"{API}{page}/{path}")
        assert (r.status_code == 200 and r.content.startswith(b"%PDF")) if good else r.status_code == 409, (path, r.text)
    assert (await w.post(f"{page}/sr-1/pickup-request"))["pickup_date"] == "2026-12-12"
    await w.post(f"{page}/it-1/pickup-request", expect=409)
    address = {"name": "Meena", "phone": "9848011122", "email": "m@example.com", "address": "New street 5", "city": "Vijayawada",
               "state": "Andhra Pradesh", "pincode": "520001"}
    await w.post(f"{page}/sr-1/delivery-address?by=Ravi", address, method="PUT")
    assert w.couriers.address[1] == "New street 5"
    await w.post(f"{page}/sr-1/delivery-address?by=Ravi", {**address, "pincode": "560001"}, method="PUT", expect=409)
    await w.post(f"{page}/it-1/delivery-address?by=Ravi", address, method="PUT", expect=409)
    p = await w.post(f"{page}/it-1/paid", {"by": "Ravi"})
    assert p["cod_paise"] == 0 and (await w.get(f"/inventory/shops/{shop}/cod"))["expected_paise"] == 100  # only sr-1's is left
    await w.post(f"{page}/it-1/paid", {"by": "Ravi"}, expect=409)
    await w.post(f"{page}/sr-1/paid", {"by": "Ravi"}, expect=409)
    await w.post(f"{page}/it-1/failed-delivery", {"action": "return", "remark": "Refused", "by": "Ravi"}, expect=409)  # it has not failed
    await w.track("it-1", "Undelivered")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    await w.post(f"{page}/it-1/failed-delivery", {"action": "reattempt", "by": "Ravi"}, expect=422)
    await w.post(f"{page}/it-1/failed-delivery", {"action": "reattempt", "reattempt_date": tomorrow, "by": "Ravi"})
    assert w.couriers.ndr[2] == "reattempt"


@case("the shop's tabs, search and summary add up")
async def _(w):
    shop = await w.shop(50000)
    for parcel_id in ("ta-1", "ta-2", "ta-3"):
        await w.send(shop, parcel_id, order_number=f"SO_{parcel_id}")
    await w.track("ta-2", "In Transit")
    await w.track("ta-3", "Delivered")
    await w.send(shop, "ta-4", customer={"name": "M", "phone": "9848011122", "email": None, "address": {"text": "Road, Vijayawada 520001", "pincode": "520001"}})
    tabs = (await w.get(f"/inventory/shops/{shop}/shipping-summary"))["tabs"]
    assert tabs == {"to_book": 0, "to_fix": 1, "being_booked": 0, "to_hand_over": 1, "on_the_way": 1, "failed_attempts": 0, "returning": 0, "delivered": 1}, tabs
    page = f"/inventory/shops/{shop}/parcels"
    assert [p["parcel_id"] for p in (await w.get(page, tab="on_the_way"))["parcels"]] == ["ta-2"]
    assert [p["parcel_id"] for p in (await w.get(page, q="so_ta-3"))["parcels"]] == ["ta-3"]
    assert (await w.get(page, q="%"))["total"] == 0 and (await w.get(page))["total"] == 4
    assert "email" in (await w.parcel(shop, "ta-4"))["message"]


@case("switching Logistics off: refused with parcels or disputes open; money left goes to staff to settle")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "off-1")
    off = lambda: w.c.delete(f"{API}/inventory/shops/{shop}")  # noqa: E731
    r = await off()
    assert r.status_code == 409 and "1 parcel is not finished" in r.json()["detail"], r.text
    weight = await w.post("/staff/money/parcel/off-1/weight-charge", {"cost_paise": 100, "charged_kg": "1", "proof_url": "https://p.test/1", "by": "Asha"})
    await w.post(f"/inventory/shops/{shop}/wallet/weight-charges/{weight['id']}/dispute", {"note": "Wrong"})
    await w.track("off-1", "Delivered")
    assert (await off()).status_code == 409  # the dispute
    await w.post(f"/staff/money/weight-charges/{weight['id']}/decide", {"won": False, "by": "Asha"})
    r = await off()
    assert r.status_code == 200 and r.json()["enabled"] is False and len(await w.issues("settle-wallet")) == 1
    settle = {"reason": "Paid back by bank", "by": "Asha", "request_id": "settle-001"}
    for _ in range(2):
        await w.post(f"/staff/money/wallets/{w.wallet_id}/settle", settle)
    assert await w.wallet(shop) == (0, 0)


@case("one client with a shop and a boutique can share one wallet, but a used wallet is never swapped away")
async def _(w):
    shop = await w.shop(50000)
    shop_wallet = w.wallet_id
    await w.post(f"/staff/money/wallets/{shop_wallet}/owners", {"kind": "boutique", "owner_id": f"b-of-{shop}"})
    same = await w.post("/staff/money/wallets/by-owner", {"kind": "boutique", "owner_id": f"b-of-{shop}"}, method="PUT")
    assert same["wallet_id"] == shop_wallet and same["balance_paise"] == 50000
    other = await w.shop(100)
    await w.post(f"/staff/money/wallets/{shop_wallet}/owners", {"kind": "shop", "owner_id": other}, expect=409)
    assert await w.wallet(other) == (100, 0)


# ================= 13.7 Cash on delivery =================

@case("COD: expected, received once, paid out once, never more than has reached us, and never in the wallet")
async def _(w):
    shop = await w.shop(50000)
    for parcel_id in ("cod-1", "cod-2"):
        await w.send(shop, parcel_id, cod=1)
    page, before = f"/inventory/shops/{shop}/cod", await w.wallet(shop)
    assert (await w.get(page))["expected_paise"] == 200
    pay = {"amount_paise": 100, "bank_ref": "NEFT0001", "by": "Asha"}
    r = await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", pay, expect=409)
    assert "₹0" in r["detail"]  # the partner has not paid us
    for _ in range(2):
        await w.post("/inventory/parcels/cod-1/cash", {"amount": 1})
    totals = await w.get(page)
    assert totals["received_paise"] == 100 and totals["expected_paise"] == 100 and totals["to_pay_paise"] == 100
    await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", pay)
    await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", pay, expect=409)
    assert (await w.get(page))["to_pay_paise"] == 0 and await w.wallet(shop) == before
    w.couriers.remitted = [{"awb": (await w.parcel(shop, "cod-2"))["awb"], "amount": 1.0}, {"awb": "STRANGER", "amount": 5.0}]
    first = await w.post("/staff/money/cod/import/2026-12-09", {"by": "Asha"})
    again = await w.post("/staff/money/cod/import/2026-12-09", {"by": "Asha"})
    assert (first["recorded"], again["recorded"]) == (1, 0) and len(first["unknown"]) == 1
    assert [c["body"]["cod_collected"] for c in w.inventory.calls if c["body"].get("cod_collected") and "cod-2" in c["path"]] == [1]


@case("COD: a parcel that comes back is no longer expected; a wrong amount goes to staff; late after 10 days")
async def _(w):
    shop = await w.shop(50000)
    for parcel_id in ("cl-1", "cl-2", "cl-3"):
        await w.send(shop, parcel_id, cod=1)
    await w.track("cl-1", "RTO Delivered")
    assert (await w.get(f"/inventory/shops/{shop}/cod"))["expected_paise"] == 200
    await w.post("/inventory/parcels/cl-2/cash", {"amount": 0.5})
    assert len(await w.issues("cod-differs")) == 1
    await w.track("cl-3", "Delivered")
    await w.sql(update(parcels_table).where(parcels_table.c.parcel_id == "cl-3").values(status_at=now() - timedelta(days=11)))
    late = [p["parcel_id"] for p in (await w.get(f"/inventory/shops/{shop}/cod"))["waiting"] if p["late"]]
    await nightly.run(w.couriers)
    assert late == ["cl-3"] and len(await w.issues("cod-late")) == 1


@case("COD: a wallet debt is set off only with the shop's agreement, and only the debt")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "so-1", cod=1)
    await w.post("/inventory/parcels/so-1/cash", {"amount": 1})
    await w.correct(w.wallet_id, -(await w.wallet(shop))[0] - 60)  # owes 60 paise
    pay = {"amount_paise": 40, "set_off_paise": 60, "bank_ref": "NEFT0002", "by": "Asha"}
    await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", pay, expect=409)
    await w.post(f"/staff/money/wallets/{w.wallet_id}", {"cod_set_off_agreed": True, "by": "Asha"}, method="PATCH")
    await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", {**pay, "amount_paise": 0, "set_off_paise": 61}, expect=409)
    totals = await w.post(f"/staff/money/cod/{w.wallet_id}/payouts", pay)
    assert totals["to_pay_paise"] == 0 and await w.wallet(shop) == (0, 0)


@case("COD: the limit per parcel, and switching it off")
async def _(w):
    shop = await w.shop(50000)
    await w.post("/staff/money/settings", {"cod_limit_paise": 100, "by": "Asha"}, method="PUT")
    assert (await w.send(shop, "cx-1", cod=1))["state"] == "BOOKED"
    two = [{"sku": "A", "name": "Dupatta", "units": 2, "selling_price": 1, "hsn_code": "6214"}]
    p = await w.send(shop, "cx-2", cod=2, items=two)
    assert p["state"] == "NEEDS_ATTENTION" and "₹1" in p["message"] and "₹2" in p["message"]
    await w.post("/staff/money/settings", {"cod_limit_paise": None, "by": "Asha"}, method="PUT")
    assert (await w.post(f"/inventory/shops/{shop}/parcels/cx-2/book-again"))["state"] == "BOOKED"
    await w.post("/staff/money/settings", {"cod_enabled": False, "by": "Asha"}, method="PUT")
    assert "not open yet" in (await w.send(shop, "cx-3", cod=1))["message"] and (await w.send(shop, "cx-4"))["state"] == "BOOKED"
    await w.post("/staff/money/settings", {"enabled": None, "by": "Asha"}, method="PUT", expect=422)


# ================= Every night =================

@case("the nightly check: books, bills, strangers, and a booking that turned up after all")
async def _(w):
    shop = await w.shop(50000)
    await w.send(shop, "ni-1")
    w.couriers.plan["ithink"] = ["timeout_booked"]
    await w.send(shop, "ni-2")
    lost = w.couriers.asked[-1][1]
    w.couriers.hidden = {lost}  # the partner does not show it for a while
    await w.age_attempts("ni-2", minutes=6)
    await w.round()
    assert (await w.parcel(shop, "ni-2"))["state"] == "BOOKED"
    result = await nightly.run(w.couriers)
    assert result == {"books_wrong": 0, "bills": 0, "booked_twice": 0, "cod_late": 0}, result
    w.couriers.hidden = set()
    first_awb = (await w.parcel(shop, "ni-1"))["awb"]
    w.couriers.bills = {"ithink": {first_awb: 42.5, "NOBODY": 80}}  # 50 paise is rounding
    result = await nightly.run(w.couriers)
    assert result["booked_twice"] == 1 and result["bills"] == 1 and len(await w.issues("bill-unknown")) == 1, result
    w.couriers.bills = {"ithink": {first_awb: 84}}
    await nightly.run(w.couriers)
    await nightly.run(w.couriers)
    assert len(await w.issues("bill-differs")) == 1  # noticed twice, told once
    async with w.engine.begin() as conn:
        await conn.execute(text("UPDATE wallets SET balance_paise = balance_paise + 1 WHERE id = :id"), {"id": w.wallet_id})
    assert [x["id"] for x in await ledger.check()] == [w.wallet_id]
    await nightly.run(w.couriers)
    assert len(await w.issues("books-differ")) == 1
    async with w.engine.begin() as conn:
        await conn.execute(text("UPDATE wallets SET balance_paise = balance_paise - 1 WHERE id = :id"), {"id": w.wallet_id})
    issue = (await w.issues("books-differ"))[0]
    await w.post(f"/staff/money/issues/{issue['id']}/close", {"by": "Asha", "note": "Put right"})
    assert await w.issues("books-differ") == []


# ================= The shop chooses the courier, then presses Book =================

async def to_choose(w, shop, parcel_id, **more):
    """A packed parcel that waits for its shop to choose, and its prices."""
    p = await w.send(shop, parcel_id, choose_courier=True, **more)
    assert p["state"] == "WAITING_FOR_COURIER" and p["can"]["can_book"] and p["can"]["can_cancel"] and not p["can"]["can_book_again"], p
    page = f"/inventory/shops/{shop}/parcels/{parcel_id}"
    return page, await w.get(f"{page}/prices")


def named(answer, name):
    return next(o for o in answer["options"] if o["courier_name"] == name)


@case("choose: the parcel waits unpriced; every courier is shown once, cheapest first; the one pressed is booked at its price")
async def _(w):
    w.couriers.extra = {"ithink": {"rto_charges": 30}}
    w.couriers.more = [Quote(provider="shiprocket", courier_id="11", courier_name="DELHIVERY  surface", rate=45, estimated_delivery_days=3),
                       Quote(provider="shiprocket", courier_id="12", courier_name="Xpress", rate=99, estimated_delivery_days=1),
                       Quote(provider="shiprocket", courier_id="13", courier_name="No price", rate=None)]
    shop = await w.shop(50000)
    page, answer = await to_choose(w, shop, "ch-1")
    assert w.couriers.asked == [] and await w.wallet(shop) == (50000, 0) and w.told("ch-1") == []
    assert (await w.get(f"/inventory/shops/{shop}/shipping-summary"))["tabs"]["to_book"] == 1
    assert [p["parcel_id"] for p in (await w.get(f"/inventory/shops/{shop}/parcels", tab="to_book"))["parcels"]] == ["ch-1"]
    assert [(o["courier_name"], o["price_paise"], o["cheapest"], o["fastest"]) for o in answer["options"]] == [
        ("Delhivery Surface", 6136, True, False), ("Blue Dart", 7080, False, False), ("Xpress", 12862, False, True)], answer
    first = answer["options"][0]
    assert first["return_price_paise"] == 3540 and first["enough"] and first["short_by_paise"] == 0 and not answer["partial"]
    assert answer["wallet_in_use"] and answer["can_spend_paise"] == 50000 and answer["valid_until"]
    assert "hiprocket" not in str(answer) and "ithink" not in str(answer).lower(), answer
    await w.round()  # the worker never books it by itself
    assert w.couriers.asked == []
    w.couriers.rates["shiprocket"] = 60  # after it was shown
    p = await w.post(f"{page}/book", {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
    assert p["state"] == "BOOKED" and p["price_paise"] == 7080 and p["paid"] and p["courier_name"] == "Blue Dart", p
    assert [a[0] for a in w.couriers.asked] == ["shiprocket"] and await w.wallet(shop) == (50000 - 7080, 0) and w.told("ch-1") == ["BOOKED"]
    assert next(iter(w.couriers.orders.values()))["request"].courier_id == "10"
    for _n in range(2):  # pressed again, also with another price
        await w.post(f"{page}/book", {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
    await w.post(f"{page}/book", {"price_id": first["price_id"], "by": "Ravi"}, expect=409)
    await w.get_fails(f"{page}/prices", 409)
    assert len(w.couriers.asked) == 1 and await w.wallet(shop) == (50000 - 7080, 0)


@case("choose: the booked parcel keeps the name that was picked, also when the partner answers with a shorter one, or late")
async def _(w):
    w.couriers.rates = {}
    w.couriers.more = [Quote(provider="shiprocket", courier_id="10", courier_name="Blue Dart Air", rate=50)]
    shop = await w.shop(50000)
    for parcel_id, does in (("cn-1", "yes"), ("cn-2", "timeout_booked")):
        page, answer = await to_choose(w, shop, parcel_id)
        w.couriers.plan["shiprocket"] = [does]
        await w.post(f"{page}/book", {"price_id": answer["options"][0]["price_id"], "by": "Ravi"})
        await w.check_now(parcel_id)
        await w.round()
        p = await w.parcel(shop, parcel_id)
        assert p["state"] == "BOOKED" and p["courier_name"] == "Blue Dart Air", p
        assert [c["body"]["courier"] for c in w.inventory.calls if c["path"].endswith(f"/{parcel_id}/updates")] == ["Blue Dart Air"]


@case("choose: an old price, another parcel's, another shop's or a made-up one books nothing")
async def _(w):
    other = await w.shop(50000)
    other_page, _answer = await to_choose(w, other, "cp-0")
    shop = await w.shop(50000)
    page, answer = await to_choose(w, shop, "cp-1")
    _page, second = await to_choose(w, shop, "cp-2")
    shown = await w.post(f"/inventory/shops/{shop}/shipping-price", {"location_id": "84ab", "delivery_postcode": "520001", "weight": 0.7,
                                                                     "length": 35, "breadth": 30, "height": 6})
    for price_id in (second["options"][0]["price_id"], _answer["options"][0]["price_id"], shown["price_id"], "made-up"):
        said = await w.post(f"{page}/book", {"price_id": price_id, "by": "Ravi"}, expect=409)
        assert "prices again" in str(said), said
    await w.post(f"/inventory/shops/{shop}/parcels/cp-0/book", {"price_id": _answer["options"][0]["price_id"], "by": "Ravi"}, expect=404)
    await w.post(f"{page}/book", {"price_id": "", "by": "Ravi"}, expect=422)
    await w.sql(update(price_quotes).values(created_at=now() - timedelta(minutes=31)))
    await w.post(f"{page}/book", {"price_id": answer["options"][0]["price_id"], "by": "Ravi"}, expect=409)
    assert w.couriers.asked == [] and await w.wallet(shop) == (50000, 0) and (await w.parcel(shop, "cp-1"))["state"] == "WAITING_FOR_COURIER"
    again = await w.get(f"{page}/prices")
    assert (await w.post(f"{page}/book", {"price_id": again["options"][0]["price_id"], "by": "Ravi"}))["state"] == "BOOKED"


@case("choose: not enough money says how much is short, holds nothing, and waits for the shop even after a recharge")
async def _(w):
    shop = await w.shop(7000)
    page, answer = await to_choose(w, shop, "cm-1")
    dear = named(answer, "Blue Dart")
    assert named(answer, "Delhivery Surface")["enough"] and not dear["enough"] and dear["short_by_paise"] == 80
    said = (await w.post(f"{page}/book", {"price_id": dear["price_id"], "by": "Ravi"}, expect=409))["detail"]
    assert said["short_by_paise"] == 80 and "₹0.80" in said["message"], said
    p = await w.parcel(shop, "cm-1")
    assert p["state"] == "WAITING_FOR_COURIER" and p["can"]["can_book"] and await w.wallet(shop) == (7000, 0) and w.couriers.asked == []
    await w.recharge(w.wallet_id, 50000)
    await w.round()
    assert w.couriers.asked == []
    assert (await w.post(f"{page}/book", {"price_id": dear["price_id"], "by": "Ravi"}))["state"] == "BOOKED"


@case("choose: the courier refuses, in each way: the money is free, nobody else is asked, and the shop chooses again")
async def _(w):
    shop = await w.shop(50000)
    for n, no in enumerate((("no", "Shiprocket: pincode is not serviceable"), ("no_left", "Not serviceable"), ("not_booked", "Not serviceable"))):
        page, answer = await to_choose(w, shop, f"cr-{n}")
        w.couriers.plan["shiprocket"] = [no]
        asked, before = len(w.couriers.asked), await w.wallet(shop)
        p = await w.post(f"{page}/book", {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
        assert p["state"] == "WAITING_FOR_COURIER" and "serviceable" in p["message"] and "hoose another courier" in p["message"], p
        assert p["price_paise"] is None and not p["paid"] and await w.wallet(shop) == before
        assert [a[0] for a in w.couriers.asked[asked:]] == ["shiprocket"]
        await w.round()
        assert len(w.couriers.asked) == asked + 1
        answer = await w.get(f"{page}/prices")
        p = await w.post(f"{page}/book", {"price_id": named(answer, "Delhivery Surface")["price_id"], "by": "Ravi"})
        assert p["state"] == "BOOKED" and p["message"] is None and w.couriers.asked[-1][0] == "ithink"


@case("choose: no answer from the courier: checked until clear, and only ever that courier")
async def _(w):
    shop = await w.shop(50000)
    page, answer = await to_choose(w, shop, "cu-1")
    w.couriers.plan["shiprocket"] = ["timeout_booked"]
    pressed = {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"}
    assert (await w.post(f"{page}/book", pressed))["state"] == "UNKNOWN" and await w.wallet(shop) == (50000, 7080)
    assert (await w.post(f"{page}/book", pressed))["state"] == "UNKNOWN"  # pressed again: the same parcel, not a second one
    await w.check_now("cu-1")
    await w.round()
    assert (await w.parcel(shop, "cu-1"))["state"] == "BOOKED" and len(w.couriers.asked) == 1 and await w.wallet(shop) == (42920, 0)
    page, answer = await to_choose(w, shop, "cu-2")
    w.couriers.plan["shiprocket"] = ["timeout_lost"] * 3
    await w.post(f"{page}/book", {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
    for _n in range(3):
        await w.age_attempts("cu-2", minutes=6)
        await w.round()
    p = await w.parcel(shop, "cu-2")
    assert p["state"] == "WAITING_FOR_COURIER" and p["message"] and await w.wallet(shop) == (42920, 0), p
    assert {a[0] for a in w.couriers.asked} == {"shiprocket"}


@case("choose: the server stops right after Book was pressed: the courier that was chosen is booked, once")
async def _(w):
    shop = await w.shop(50000)
    page, answer = await to_choose(w, shop, "cs-1")
    real, inventory_service.booking.run = inventory_service.booking.run, None
    try:
        await w.c.post(f"{API}{page}/book", json={"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
    finally:
        inventory_service.booking.run = real
    assert (await w.parcel(shop, "cs-1"))["state"] == "BOOKING" and w.couriers.asked == []
    await w.sql(update(parcels_table).values(updated_at=now() - timedelta(minutes=6)))
    await w.round()
    p = await w.parcel(shop, "cs-1")
    assert p["state"] == "BOOKED" and p["courier_name"] == "Blue Dart" and await w.wallet(shop) == (42920, 0), p


@case("choose: our own account is empty: it waits for us; the shop may choose again, and after a day it has to")
async def _(w):
    shop = await w.shop(50000)
    for n in range(2):
        page, answer = await to_choose(w, shop, f"ce-{n}")
        w.couriers.plan["shiprocket"] = [("no", "Insufficient wallet balance")]
        p = await w.post(f"{page}/book", {"price_id": named(answer, "Blue Dart")["price_id"], "by": "Ravi"})
        assert p["state"] == "WAITING_FOR_SCALEEZY" and p["can"]["can_book_again"] and await w.wallet(shop) == (50000, 7080), p
        assert len(await w.issues("waiting-for-us")) == 1
        if n:
            await w.sql(update(parcel_bookings).values(waiting_since=now() - timedelta(hours=25)))
            await w.round()
            p = await w.parcel(shop, f"ce-{n}")
            assert "hoose" in p["message"], p
        else:
            p = await w.post(f"{page}/book-again")
        assert p["state"] == "WAITING_FOR_COURIER" and await w.wallet(shop) == (50000, 0) and await w.issues("waiting-for-us") == [], p
    assert [a[0] for a in w.couriers.asked] == ["shiprocket"] * 2


@case("choose: cancelled while it waits; a cancelled one is never booked")
async def _(w):
    shop = await w.shop(50000)
    page, answer = await to_choose(w, shop, "cc-1")
    await w.post(f"{page}/cancel", {"by": "Ravi"})
    assert w.told("cc-1") == ["CANCELLED"]
    await w.post(f"{page}/book", {"price_id": answer["options"][0]["price_id"], "by": "Ravi"}, expect=409)
    await w.post("/inventory/parcels/cc-1/book-again", expect=409)
    assert w.couriers.asked == [] and await w.wallet(shop) == (50000, 0)


@case("choose: no pickup yet, a bad address, a partner down, cash on delivery, and a shop without a wallet")
async def _(w):
    shop = await w.shop(50000)
    p = await w.send(shop, "cx-1", choose_courier=True, pickup={"location_id": "new", "name": "Second Store"})
    page = f"/inventory/shops/{shop}/parcels/cx-1"
    assert p["state"] == "WAITING_FOR_COURIER"
    assert "setting up courier pickups for Second Store" in await w.get_fails(f"{page}/prices", 409)
    await w.post(f"/inventory/shops/{shop}/pickups/new", {"name": "Second Store", "postcode": "500001", "ithink_warehouse_id": 95}, method="PUT")
    answer = await w.get(f"{page}/prices")
    assert [o["courier_name"] for o in answer["options"]] == ["Delhivery Surface"] and not answer["partial"]
    await w.send(shop, "cx-2", choose_courier=True, customer={"name": "M", "phone": "9848011122", "address": {"text": "No pin here"}})
    assert "PIN code" in await w.get_fails(f"/inventory/shops/{shop}/parcels/cx-2/prices", 409)
    w.couriers.rates = {"shiprocket": 50}
    _page, answer = await to_choose(w, shop, "cx-3")
    assert answer["partial"] and len(answer["options"]) == 1
    w.couriers.rates = {}
    await w.get_fails(f"{_page}/prices", 503)
    w.couriers.rates = {"shiprocket": 50, "ithink": 42}
    w.couriers.more = [Quote(provider="ithink", courier_id="x", courier_name="Prepaid only", rate=20, cod_available=False)]
    _page, answer = await to_choose(w, shop, "cx-4", cod=1)
    assert [o["courier_name"] for o in answer["options"]] == ["Delhivery Surface", "Blue Dart"]
    await w.post(f"{_page}/book", {"price_id": answer["options"][0]["price_id"], "by": "Ravi"})
    assert (await w.get(f"/inventory/shops/{shop}/cod"))["expected_paise"] == 100
    free = await w.shop(wallet=False)
    _page, answer = await to_choose(w, free, "cx-5")
    assert not answer["wallet_in_use"] and all(o["enough"] and o["short_by_paise"] == 0 for o in answer["options"])
    assert (await w.post(f"{_page}/book", {"price_id": answer["options"][-1]["price_id"], "by": "Ravi"}))["state"] == "BOOKED"
    assert w.couriers.asked[-1][0] == "shiprocket" and await w.wallet(free) == (0, 0)


# ================= Boutiques: the same wallet, the same rules =================

ADDRESS = {"contact_name": "Jyoti", "phone": "9876543210", "email": "studio@lakshmi.example", "address": "Shop 12, Road No 3", "city": "Hyderabad",
           "state": "Telangana", "pincode": "500034"}
ORDER = {"customer": {"name": "Ananya Rao", "phone": "9123456780", "email": "ananya@example.com", "address": "Flat 402, Lake View", "city": "Bengaluru",
                      "state": "Karnataka", "pincode": "560038"},
         "items": [{"name": "Silk Saree", "quantity": 1, "price": 1, "hsn_code": "5007"}], "payment": "prepaid",
         "weight": 0.5, "length": 30, "breadth": 25, "height": 5}


async def a_boutique(w, balance, wallet=True):
    w.n += 1
    bid = f"bq-{w.n}"
    await w.post(f"/staff/boutiques/{bid}/pickups/import", {**ADDRESS, "boutique_name": bid, "is_default": True, "by": "test",
                                                            "shiprocket_location": f"SCZ {bid}", "ithink_warehouse_id": 900 + w.n, "ithink_status": "approved"})
    w.wallet_id = (await w.post("/staff/money/wallets/by-owner", {"kind": "boutique", "owner_id": bid}, method="PUT"))["wallet_id"]
    await w.post(f"/staff/money/wallets/{w.wallet_id}", {"by": "test", "enforced": wallet}, method="PATCH")
    if balance:
        await w.correct(w.wallet_id, balance)
    return bid


async def options(w, bid, **more):
    answer = await w.get(f"/boutiques/{bid}/quotes", delivery_postcode="560038", weight=0.5, **more)
    return {o["courier_name"]: o for o in answer["options"]}


async def b_wallet(w, bid):
    view = await w.get(f"/boutiques/{bid}/wallet")
    return round((view["available"] + view["held"]) * 100), round(view["held"] * 100)


@case("boutique: sees our price and never the partner's rate; held, charged, refunded on cancel")
async def _(w):
    bid = await a_boutique(w, 50000)
    found = await options(w, bid)
    assert found["Delhivery Surface"]["rate"] == 61.36 and found["Blue Dart"]["rate"] == 70.8, found
    await w.post("/staff/money/margins", {"margin_paise": 9000, "by": "Asha"})  # after it was shown
    s = await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": found["Delhivery Surface"]["quote_id"], "order_number": "BQ-1"})
    assert s["status"] == "BOOKED" and s["rate"] == 61.36 and await b_wallet(w, bid) == (50000 - 6136, 0)
    assert (await w.post(f"/boutiques/{bid}/shipments/{s['id']}/cancel"))["status"] == "CANCELLED" and await b_wallet(w, bid) == (50000, 0)


@case("boutique: a failed delivery is answered for either courier; refused, staff are told with its name")
async def _(w):
    bid, day = await a_boutique(w, 50000), (date.today() + timedelta(days=1)).isoformat()
    for courier, provider, number in (("Blue Dart", "shiprocket", "BQ-F1"), ("Delhivery Surface", "ithink", "BQ-F2")):
        found = await options(w, bid)
        s = await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": found[courier]["quote_id"], "order_number": number})
        page = f"/boutiques/{bid}/shipments/{s['id']}"
        w.couriers.readings[s["awb"]] = {"text": "Undelivered", "time": None}
        await shipment_service.refresh(bid)
        assert (await w.get(page))["can_retry_delivery"] and await w.issues("delivery-failed") == []
        w.couriers.ndr_answer = (False, "NDR window closed")
        await w.post(f"{page}/failed-delivery", {"action": "reattempt", "reattempt_date": day}, expect=400)
        told = await w.issues("delivery-failed")
        assert len(told) == 1 and number in told[0]["message"] and bid in told[0]["message"], told
        w.couriers.ndr_answer = (True, "ok")
        assert day in (await w.post(f"{page}/failed-delivery", {"action": "reattempt", "reattempt_date": day}))["message"]
        assert w.couriers.ndr == (provider, s["awb"], "reattempt") and await w.issues("delivery-failed") == []
        w.couriers.ndr_answer = RuntimeError("no answer")
        await w.post(f"{page}/failed-delivery", {"action": "return", "remark": "Refused"}, expect=502)
        assert len(await w.issues("delivery-failed")) == 1
        w.couriers.readings[s["awb"]] = {"text": "Delivered", "time": None}
        await shipment_service.refresh(bid)
        assert await w.issues("delivery-failed") == []
        w.couriers.ndr_answer = (True, "ok")


@case("boutique: short of money, refused, timed out, lost: each ends right")
async def _(w):
    bid = await a_boutique(w, 7000)
    found = await options(w, bid)
    cheap, dear = found["Delhivery Surface"]["quote_id"], found["Blue Dart"]["quote_id"]
    r = await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": dear, "order_number": "BQ-10"}, expect=402)
    assert "₹70.80 needed, ₹70.00 available" in r["detail"] and "Add ₹0.80 or more" in r["detail"], r
    assert w.couriers.asked == [] and await w.get(f"/boutiques/{bid}/shipments") == []
    w.couriers.plan["ithink"] = [("no", "Pincode not serviceable"), ("no", "Insufficient wallet balance"), "timeout_booked"]
    for number in ("BQ-11", "BQ-12"):
        await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": cheap, "order_number": number}, expect=400)
        assert await b_wallet(w, bid) == (7000, 0)
    assert len(await w.issues("partner-empty")) == 1
    r = await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": cheap, "order_number": "BQ-13"}, expect=504)
    assert r["detail"]["shipment"]["status"] == "UNKNOWN" and await b_wallet(w, bid) == (7000, 6136)
    await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": cheap, "order_number": "BQ-13"}, expect=409)  # the same number again
    assert await b_wallet(w, bid) == (7000, 6136)
    await w.sql(update(boutique_models.boutique_shipments).where(boutique_models.boutique_shipments.c.order_number == "BQ-13").values(
        created_at=now() - timedelta(minutes=6)))
    await shipment_service.settle_unclear()  # nobody pressed "check"
    s = (await w.get(f"/boutiques/{bid}/shipments", order_number="BQ-13"))[0]
    assert s["status"] == "BOOKED" and await b_wallet(w, bid) == (7000 - 6136, 0)
    w.couriers.readings[s["awb"]] = {"text": "Shipment Lost", "time": None}
    await w.post(f"/boutiques/{bid}/shipments/refresh")
    assert await b_wallet(w, bid) == (7000, 0)


@case("boutique: Shiprocket's leftover order is cancelled; money held by a stopped server is settled")
async def _(w):
    bid = await a_boutique(w, 50000)
    dear = (await options(w, bid))["Blue Dart"]["quote_id"]
    w.couriers.plan["shiprocket"] = [("no_left", "Courier not available")]
    await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": dear, "order_number": "BQ-20"}, expect=400)
    assert len(w.couriers.cancels) == 1 and await b_wallet(w, bid) == (50000, 0)
    price = {"price_paise": 100, "cost_paise": 80, "margin_paise": 20, "gst_paise": 0, "return_paise": 0}
    await ledger.hold(w.wallet_id, ("shipment", "BQ-NEVER-SAVED"), price, 0)
    await w.sql(update(wallet_holds).where(wallet_holds.c.ref_id == "BQ-NEVER-SAVED").values(created_at=now() - timedelta(minutes=11)))
    await shipment_service.settle_unclear()
    assert await b_wallet(w, bid) == (50000, 0)


@case("boutique: cash on delivery switched off is said as 400; the CRM reads 404 and 409 on quotes as 'no pickup address'")
async def _(w):
    bid = await a_boutique(w, 50000)
    await w.post("/staff/money/settings", {"cod_enabled": False, "by": "Asha"}, method="PUT")
    r = await w.c.get(f"{API}/boutiques/{bid}/quotes", params={"delivery_postcode": "560038", "weight": 0.5, "cod": True})
    assert r.status_code == 400 and "Cash on delivery is not open yet" in r.json()["detail"], (r.status_code, r.text)
    assert len(await options(w, bid)) == 2  # prepaid is not touched
    # And a boutique with no pickup address still answers 404 or 409, which the CRM relies on
    r = await w.c.get(f"{API}/boutiques/no-pickup/quotes", params={"delivery_postcode": "560038", "weight": 0.5})
    assert r.status_code in (404, 409), r.text


@case("boutique without a wallet: the partner's rate and behaviour, exactly as before")
async def _(w):
    bid = await a_boutique(w, 0, wallet=False)
    found = await options(w, bid)
    assert found["Delhivery Surface"]["rate"] == 42
    s = await w.post(f"/boutiques/{bid}/shipments", {**ORDER, "quote_id": found["Delhivery Surface"]["quote_id"], "order_number": "BQ-30"})
    assert s["status"] == "BOOKED" and s["rate"] == 42 and await b_wallet(w, bid) == (0, 0)


# ================= At the same moment (real row locks) =================

@together("choose: two couriers pressed five times each at once: one is booked, and charged once")
async def _(w):
    for n in range(5):
        shop = await w.shop(100000)
        page, answer = await to_choose(w, shop, f"cb-{n}")
        asked = len(w.couriers.asked)
        answers = await asyncio.gather(*(w.c.post(f"{API}{page}/book", json={"price_id": o["price_id"], "by": "Ravi"})
                                         for o in answer["options"] * 5))
        assert {r.status_code for r in answers} <= {200, 409}, [r.text for r in answers]
        p = await w.parcel(shop, f"cb-{n}")
        assert p["state"] == "BOOKED" and len(w.couriers.asked) == asked + 1 and await w.wallet(shop) == (100000 - p["price_paise"], 0)


@together("choose: Book and Cancel pressed at the same moment: never both")
async def _(w):
    for n in range(8):
        shop = await w.shop(50000)
        page, answer = await to_choose(w, shop, f"cz-{n}")
        await asyncio.gather(w.c.post(f"{API}{page}/book", json={"price_id": answer["options"][0]["price_id"], "by": "Ravi"}),
                             w.c.post(f"{API}{page}/cancel", json={"by": "Ravi"}))
        p, balance = await w.parcel(shop, f"cz-{n}"), await w.wallet(shop)
        assert (p["state"], p["status"], balance) in (("BOOKED", "BOOKED", (43864, 0)), ("BOOKED", "CANCELLED", (50000, 0)),
                                                      ("CANCELLED", "CANCELLED", (50000, 0))), (p, balance)


@together("two parcels packed at the same second, money for one: one books, one waits")
async def _(w):
    for n in range(5):
        shop = await w.shop(6136)
        await asyncio.gather(*(w.send(shop, f"race-{n}-{i}") for i in range(4)))
        states = sorted([(await w.parcel(shop, f"race-{n}-{i}"))["state"] for i in range(4)])
        assert states == ["BOOKED"] + ["WAITING_FOR_MONEY"] * 3 and await w.wallet(shop) == (0, 0), states


@together("a recharge while the worker is also booking: each waiting parcel goes once")
async def _(w):
    shop = await w.shop()
    ids = [f"rw-{i}" for i in range(6)]
    for parcel_id in ids:
        await w.send(shop, parcel_id)
    await asyncio.gather(w.recharge(w.wallet_id, 100000), w.round(), w.round(), w.round(), *(
        w.c.post(f"{API}/inventory/shops/{shop}/parcels/{p}/book-again", json={}) for p in ids))
    await w.round()
    assert all([(await w.parcel(shop, p))["state"] == "BOOKED" for p in ids]) and len(w.couriers.asked) == 6
    assert await w.wallet(shop) == (100000 - 6 * 6136, 0)


@together("the same recharge, correction, refund and payout pressed ten times at once: each counts once")
async def _(w):
    shop = await w.shop()
    ten = lambda path, body: asyncio.gather(*(w.c.post(f"{MONEY}{path}", json=body) for _ in range(10)))  # noqa: E731
    answers = await ten(f"/wallets/{w.wallet_id}/recharges", {"amount_paise": 50000, "utr": "SAMEUTR001", "by": "Asha"})
    assert sorted(r.status_code for r in answers) == [201] + [409] * 9, [r.text for r in answers]
    asked = await w.post(f"/inventory/shops/{shop}/wallet/bank-recharges", {"amount_paise": 50000, "utr": "SAMEUTR002", "by": "Ravi"})
    answers = await ten(f"/recharges/{asked['id']}/confirm", {"by": "Asha"})
    assert sorted(r.status_code for r in answers) == [200] + [409] * 9
    answers = await ten(f"/wallets/{w.wallet_id}/corrections", {"amount_paise": -1000, "reason": "test", "by": "Asha", "request_id": "same-request"})
    assert {r.status_code for r in answers} == {200}, [r.text for r in answers]
    assert await w.wallet(shop) == (99000, 0)
    await w.send(shop, "ten-1", cod=1)
    await w.post("/inventory/parcels/ten-1/cash", {"amount": 1})
    # Five different transfers of the same ₹1, then the same one ten times: ₹1 goes out, once.
    await asyncio.gather(*(w.c.post(f"{MONEY}/cod/{w.wallet_id}/payouts", json={"amount_paise": 100, "bank_ref": f"OTHER{i:04d}", "by": "Asha"}) for i in range(5)))
    assert (await w.get(f"/inventory/shops/{shop}/cod"))["paid_out_paise"] == 100
    await w.send(shop, "ten-2", cod=1)
    await w.post("/inventory/parcels/ten-2/cash", {"amount": 1})
    answers = await ten(f"/cod/{w.wallet_id}/payouts", {"amount_paise": 100, "bank_ref": "SAMEPAYOUT", "by": "Asha"})
    assert sorted(r.status_code for r in answers) == [201] + [409] * 9
    assert (await w.get(f"/inventory/shops/{shop}/cod"))["paid_out_paise"] == 200
    await asyncio.gather(*(w.c.post(f"{API}/inventory/shops/{shop}/parcels/ten-1/cancel", json={"by": "Ravi"}) for _ in range(10)))
    assert await w.wallet(shop) == (99000 - 6136, 0)  # ten-1 came back once; ten-2 is on its way


@together("one online payment reported twenty times at once: credited once; its refund ten times: taken back once")
async def _(w):
    async with razorpay() as rzp:
        shop = await w.shop()
        page = f"/inventory/shops/{shop}/wallet"
        started = await start(w, page)
        payment = rzp.pay(started["checkout"]["order_id"])
        path = f"{page}/recharges/{started['recharge']['id']}"
        await asyncio.gather(*(hook(w, "payment.captured", payment=payment) for _ in range(10)),
                             *(w.post(f"{path}/verify", handback(started, payment)) for _ in range(5)), *(w.post(f"{path}/sync") for _ in range(5)))
        assert await w.wallet(shop) == (48820, 0)
        refund = {"id": "rfnd_7", "payment_id": payment["id"], "amount": 10000}
        await asyncio.gather(*(hook(w, "refund.processed", refund=refund) for _ in range(10)))
        assert await w.wallet(shop) == (38820, 0)


@together("online: paid, partly refunded, taken back by staff and disputed, all at the same moment: the money goes in once and out once")
async def _(w):
    async with razorpay() as rzp:
        for _ in range(5):
            shop = await w.shop(balance=10000)
            page = f"/inventory/shops/{shop}/wallet"
            done, payment = await paid(w, rzp, page)
            payin = (await w.get(f"{page}/bank-recharges"))[0]
            parts = [rzp.refund(payment, 10000) for _ in range(4)]

            async def staff():
                r = await w.c.post(f"{API}/staff/money/recharges/{payin['id']}/reverse", json={"by": "Asha", "reason": "At the same moment"})
                assert r.status_code in (200, 409), r.text
            await asyncio.gather(staff(), *(hook(w, "refund.processed", refund=p) for p in parts * 2), hook(w, "payment.captured", payment=payment),
                                 hook(w, "payment.dispute.lost", dispute={"id": f"disp_{shop}", "payment_id": payment["id"], "amount": 50000}))
            assert await w.wallet(shop) == (10000, 0), await w.wallet(shop)
            assert (await w.get(f"{page}/recharges"))[0]["taken_back"] == done["credited"]


@together("online: the refund and the payment are told at the same moment: never the full amount kept")
async def _(w):
    async with razorpay() as rzp:
        for _ in range(8):
            shop = await w.shop()
            page = f"/inventory/shops/{shop}/wallet"
            started = await start(w, page)
            payment = rzp.pay(started["checkout"]["order_id"])
            back = rzp.refund(payment, 10000)
            await asyncio.gather(hook(w, "payment.captured", payment=payment), hook(w, "refund.processed", refund=back),
                                 w.post(f"{page}/recharges/{started['recharge']['id']}/sync"), hook(w, "refund.processed", refund=back))
            assert await w.wallet(shop) == (38820, 0), await w.wallet(shop)


@together("money moved both ways between two shops at once: no deadlock, nothing lost")
async def _(w):
    a, a_id = await w.shop(50000), w.wallet_id
    b, b_id = await w.shop(50000), w.wallet_id
    move = lambda i, x, y: w.post(f"/staff/money/wallets/{x}/move", {"to_wallet_id": y, "amount_paise": 100, "reason": "test", "by": "A",  # noqa: E731
                                                                     "request_id": f"both-ways-{i}-{x}"})
    await asyncio.gather(*(move(i, *((a_id, b_id) if i % 2 else (b_id, a_id))) for i in range(20)))
    assert (await w.wallet(a))[0] + (await w.wallet(b))[0] == 100000


@together("a brand-new shop asked for by many calls at once gets one wallet")
async def _(w):
    ids = await asyncio.gather(*(w.get("/inventory/shops/brand-new/wallet") for _ in range(10)))
    assert len({x["wallet_id"] for x in ids}) == 1


@together("two servers settling the same unclear parcel: booked and charged once")
async def _(w):
    shop = await w.shop(50000)
    w.couriers.plan["ithink"] = ["timeout_booked"]
    await w.send(shop, "two-1")
    await w.check_now("two-1")
    await asyncio.gather(*(inventory_service.booking.settle_unclear() for _ in range(6)))
    assert (await w.parcel(shop, "two-1"))["state"] == "BOOKED" and await w.kinds(shop) == ["correction", "hold", "charge"] and w.told("two-1") == ["BOOKED"]


# ================= Running them =================

async def always_true(w):
    """After every test, whatever it did: the books add up, and no parcel has two couriers."""
    assert await ledger.check() == [], "the books do not add up"
    async with w.engine.connect() as conn:
        rows = (await conn.execute(select(booking_attempts.c.parcel_id, booking_attempts.c.order_number, booking_attempts.c.state))).all()
        charges = (await conn.execute(select(wallet_entries.c.ref_kind, wallet_entries.c.ref_id).where(wallet_entries.c.kind == "charge"))).all()
        assert (await conn.execute(select(cod_entries.c.id).where(cod_entries.c.amount_paise <= 0))).first() is None
    assert len(charges) == len(set(charges)), "a parcel was charged twice"
    booked = [r.parcel_id for r in rows if r.state == "BOOKED"]
    assert len(booked) == len(set(booked)), "a parcel was booked twice"
    ours = {r.order_number for r in rows}
    standing = {}
    for number, order in w.couriers.orders.items():
        if number in ours and order["awb"] and not order["cancelled"] and number not in w.couriers.hidden:
            standing.setdefault(next(r.parcel_id for r in rows if r.order_number == number), []).append(number)
    twice = {p: n for p, n in standing.items() if len(n) > 1 and p != "ni-2"}  # ni-2 is the case where the partner hid it
    assert not twice, f"the partners have two couriers for {twice}"


async def run_tests(only=None):
    url = os.environ.get("WALLET_TEST_DATABASE_URL")
    engine = db.build_engine(url) if url else create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    print(f"Database: {engine.url.render_as_string(hide_password=True)}\n")
    private, _ = rsa_keys()
    couriers, inventory = FakeCouriers(), FakeInventory()
    real = (inventory_service.http, inventory_service.logistics, inventory_service.booking.partners, shipment_service.partners, partners.after_booking,
            partners.track, settings.INVENTORY_EVENTS_SECRET)
    inventory_service.http = InventoryHttpClient(signer=InventoryTokenSigner(private_key=private, key_id="t"), base_url="https://inventory.test/api",
                                                 transport=httpx.MockTransport(inventory.handler))
    inventory_service.logistics = inventory_service.booking.partners = shipment_service.partners = couriers
    settings.INVENTORY_EVENTS_SECRET = SecretStr(SECRET)

    async def after_booking(provider, booking, request_pickup=True):
        return {"label_url": "https://labels.test/1.pdf", "problem": None}
    partners.after_booking, partners.track = after_booking, couriers.track

    failed = []
    tests = TESTS + (TOGETHER if url else [])
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client:
            for title, test in tests:
                if only and only not in title:
                    continue
                await db.create_tables()  # registers the tables the first time
                async with engine.begin() as conn:
                    await conn.run_sync(db.metadata.drop_all)
                await db.create_tables()
                couriers.reset()
                inventory.calls.clear()
                w = World(client, couriers, inventory, engine)
                # The amounts in these tests were worked out with GST added to both partners' rates.
                await w.post("/staff/money/settings", {"ithink_rate_includes_gst": False, "by": "test"}, method="PUT")
                try:
                    await test(w)
                    await always_true(w)
                    print(f"OK    {title}")
                except Exception as exc:
                    failed.append(title)
                    import traceback
                    where = [f for f in traceback.extract_tb(exc.__traceback__) if "test_shipping_wallet" in f.filename][-1]
                    print(f"FAIL  {title}\n      line {where.lineno}: {where.line}\n      {exc.__class__.__name__}: {str(exc)[:600]}")
    finally:
        (inventory_service.http, inventory_service.logistics, inventory_service.booking.partners, shipment_service.partners, partners.after_booking,
         partners.track, settings.INVENTORY_EVENTS_SECRET) = real
        await db.close_engine()

    if not url:
        print(f"\n({len(TOGETHER)} tests of things happening at the same moment need WALLET_TEST_DATABASE_URL.)")
    if failed:
        print(f"\n{len(failed)} of {len(tests)} FAILED")
        sys.exit(1)
    print(f"\n>>> ALL {len(tests)} TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)  # the tests make things fail on purpose
    asyncio.run(run_tests(sys.argv[1] if len(sys.argv) > 1 else None))
