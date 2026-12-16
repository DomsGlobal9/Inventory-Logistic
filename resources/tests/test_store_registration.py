"""Pickup addresses registered by themselves: a shop's stores and a boutique's addresses (src/store_app).
Offline: the courier partners are pretend ones.

    python resources/tests/test_store_registration.py ["part of a title"]

WALLET_TEST_DATABASE_URL=postgresql://... also runs the cases where things happen at the same moment.
"""
import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.boutique_app.models import boutique_pickups
from src.boutique_app.partners import PickupMatchError
from src.boutique_app.services import boutique_service
from src.config.env_config import settings
from src.core import db
from src.inventory_app.services import inventory_service
from src.main import app
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
from src.store_app.models import store_addresses
from src.store_app.services import store_service
from test_inventory_integration import SECRET, FakeInventory
from test_shipping_wallet import FakeCouriers, World, now

HOME = {"name": "Main Store", "contact_name": "Jyoti", "phone": "9876543210", "email": "shop@lakshmi.example",
        "address": "Shop 12, Road No 3, Banjara Hills", "pincode": "500034"}
MOVED = {**HOME, "address": "Plot 7, Beach Road, Near Park", "pincode": "520001"}


class FakePickups:
    """Both partners' lists of pickup addresses."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.sr, self.it, self.asked = {}, {}, 0    # name -> {address, verified}; id -> {address, status}
        self.sr_fails = self.it_fails = None        # an exception to answer with
        self.sr_lost = False                        # it arrives, the answer does not
        self.verified_at_once, self.match, self.slow = False, True, 0

    async def shiprocket_names(self):
        self.asked += 1
        if isinstance(self.sr_fails, ShiprocketUnavailableError):
            raise self.sr_fails
        return {n.lower() for n in self.sr}

    async def shiprocket_verified(self):
        self.asked += 1
        return {n.lower() for n, v in self.sr.items() if v["verified"]}

    async def add_shiprocket(self, name, pickup):
        self.asked += 1
        await asyncio.sleep(self.slow)
        if self.sr_fails:
            raise self.sr_fails
        assert name.lower() not in {n.lower() for n in self.sr} and len(name) <= 36 and len(pickup["address"]) <= 80 and len(pickup["address_2"] or "") <= 80
        self.sr[name] = {"address": pickup["address"], "pincode": pickup["pincode"], "email": pickup["email"], "verified": self.verified_at_once}
        if self.sr_lost:
            self.sr_lost = False
            raise asyncio.TimeoutError()
        return {"pickup_location": name, "phone_verified": self.verified_at_once}

    async def ithink_ids(self, state, city, others=()):
        self.asked += 1
        if not self.match:
            raise PickupMatchError(f"iThink has no city called '{city}'")
        return 36, 4492

    async def add_ithink(self, company, pickup, state_id, city_id):
        self.asked += 1
        if self.it_fails:
            raise self.it_fails
        self.it[901 + len(self.it)] = {"company": company, "address": pickup["address"], "ids": (state_id, city_id), "status": "pending"}
        return 900 + len(self.it)

    async def ithink_status(self, warehouse_id):
        self.asked += 1
        return self.it[warehouse_id]["status"]

    def approve(self):
        for w in self.it.values():
            w["status"] = "approved"


TESTS, TOGETHER = [], []


def case(title, only_postgres=False):
    def add(fn):
        (TOGETHER if only_postgres else TESTS).append((title, fn))
        return fn
    return add


async def switch(w, on):
    """What an owner does on the admin page, Settings."""
    await w.post("/staff/money/settings", {"store_registration": on, "by": "Asha"}, method="PUT")


async def send(w, shop="lakshmi", store="main", expect=200, **changes):
    r = await w.post(f"/inventory/shops/{shop}/stores/{store}", {**HOME, **changes}, method="PUT", expect=expect)
    assert "hiprocket" not in str(r) and "ithink" not in str(r).lower(), r
    return r


async def store(w, shop="lakshmi", store="main"):
    rows = await w.get(f"/inventory/shops/{shop}/stores")
    assert "hiprocket" not in str(rows) and "ithink" not in str(rows).lower(), rows
    return next(r for r in rows if r["location_id"] == store)


async def link(w, shop="lakshmi", store="main"):
    return next((r for r in await w.get(f"/inventory/shops/{shop}/pickups") if r["location_id"] == store), None)


async def later(w, **by):
    """As if this much time had passed, and the background round came."""
    for table in (store_addresses, boutique_pickups):
        async with w.engine.begin() as conn:
            for r in (await conn.execute(select(table.c.id, table.c.retry_at, table.c.busy_until))).all():
                back = {k: v - timedelta(**by) for k, v in (("retry_at", r.retry_at), ("busy_until", r.busy_until)) if v}
                if back:
                    await conn.execute(update(table).where(table.c.id == r.id).values(**back))
    await boutique_service.refresh_waiting()
    await store_service.work()


async def todo(w):
    return (await w.get("/staff/stores"))["stores"]


# ================= A shop's store =================

@case("a complete store is registered with both by itself; the first that can collect makes it ready, the second joins")
async def _(w, p):
    assert (await send(w))["status"] == "IN_PROGRESS"
    assert len(p.sr) == len(p.it) == 1 and next(iter(p.sr)).startswith("SCZ-S") and next(iter(p.it.values()))["company"] == "Main Store (SCZ-S1)"
    s = await store(w)
    assert s["status"] == "IN_PROGRESS" and "don't need to do anything" in s["message"] and await link(w) is None
    asked = p.asked
    for _n in range(3):  # sent again every hour
        await send(w)
    await send(w, address="shop 12 road no 3  BANJARA hills")  # only typed differently
    assert p.asked == asked and len(p.sr) == len(p.it) == 1
    p.approve()
    await later(w)
    s, l = await store(w), await link(w)
    assert s == {"location_id": "main", "name": "Main Store", "status": "READY", "message": None, "changing": False}, s
    assert l["ithink_warehouse_id"] == 901 and l["shiprocket_location"] is None and l["postcode"] == "500034", l  # its phone is not verified yet
    next(iter(p.sr.values()))["verified"] = True  # somebody did it in Shiprocket's panel
    await later(w)
    assert (await link(w))["shiprocket_location"] == next(iter(p.sr)) and await todo(w) == [] and await w.issues("store-setup") == []


@case("what cannot be used is said in words, and nothing is sent")
async def _(w, p):
    for change, words in (({"pincode": "999999"}, "was not found"), ({"pincode": "5000"}, "6-digit"), ({"phone": "12345"}, "10-digit"), ({"email": "shop"}, "email"),
                          ({"address": "Shop"}, "full address"), ({"address": "Very long street name, " * 12}, "too long"), ({"contact_name": "", "name": ""}, "name of the person")):
        said = (await send(w, expect=400, **change))["detail"]
        assert words in said, (change, said)
    assert p.asked == 0 and await w.get("/inventory/shops/lakshmi/stores") == []
    assert (await send(w, phone="+91 98765 43210"))["status"] == "IN_PROGRESS"
    long = "Flat 402, Lake View Apartments, Second Cross Road, Opposite the Old Water Tank, Near City Market, Jubilee Hills Extension"
    await send(w, store="long", address=long)
    assert len(p.sr) == 2


@case("off unless an owner switches it on in Settings, and who did it is kept")
async def _(w, p):
    from src.config.wallet_config import DEFAULTS
    assert DEFAULTS["store_registration"] is False
    history = (await w.get("/staff/money/settings"))["history"]
    assert any(h["name"] == "store_registration" and h["value"] is True and h["by"] == "Asha" for h in history), history


@case("switched off: the details are kept and no partner is asked; switched on, it goes by itself")
async def _(w, p):
    await switch(w, False)
    assert (await send(w))["status"] == "IN_PROGRESS"
    await later(w, hours=5)
    assert p.asked == 0
    row = (await w.get("/staff/stores", show="all"))
    assert row["registration_on"] is False and row["stores"][0]["todo"] is None
    await w.post(f"/staff/stores/{row['stores'][0]['id']}/retry", {"by": "Asha"}, expect=409)
    await switch(w, True)
    await later(w)
    assert len(p.sr) == len(p.it) == 1


@case("a new address: the old one is used until the new one is ready; parcels are never without a store in between")
async def _(w, p):
    p.verified_at_once = True
    await send(w)
    old = await link(w)
    p.verified_at_once = False
    s = await send(w, **MOVED)
    assert s["status"] == "READY" and s["changing"] and "old address" in s["message"] and (await link(w)) == old, s
    await send(w, **MOVED)  # the hourly repeat
    assert len(p.sr) == len(p.it) == 2
    new = next(r for r in (await w.get("/staff/stores", show="all"))["stores"] if r["status"] == "VERIFYING")
    await w.post(f"/staff/stores/{new['id']}/ask-shop", {"by": "Asha", "reason": "The building has no number."})
    s = await store(w)
    assert s["status"] == "READY" and "needs a correction" in s["message"] and "no number" in s["message"], s  # Inventory's screen looks for these words
    await send(w, **{**MOVED, "contact_name": "Meena"})
    assert len(p.sr) == len(p.it) == 2
    p.approve()
    await later(w)
    s, l = await store(w), await link(w)
    assert s["status"] == "READY" and not s["changing"] and l["postcode"] == "520001" and l["ithink_warehouse_id"] == 902 and l["shiprocket_location"] is None, (s, l)


@case("it changes its mind: twice moved, moved back, and back again: each address is registered once")
async def _(w, p):
    p.verified_at_once = True
    await send(w)
    home = await link(w)
    p.verified_at_once = False
    await send(w, **MOVED)
    await send(w, **HOME)  # back before the new one was ready
    s = await store(w)
    assert s["status"] == "READY" and not s["changing"] and (await link(w))["shiprocket_location"] == home["shiprocket_location"], s
    for v in p.sr.values():
        v["verified"] = True
    await later(w)
    assert (await link(w))["postcode"] == "500034"  # the one it left is not taken up by itself
    await send(w, **MOVED)
    await later(w)
    assert (await link(w))["postcode"] == "520001" and not (await store(w))["changing"]
    await send(w, **HOME)
    assert (await link(w))["postcode"] == "500034" and len(p.sr) == len(p.it) == 2


@case("another name or email registers nothing")
async def _(w, p):
    p.verified_at_once = True
    await send(w)
    asked = p.asked
    s = await send(w, name="Banjara Store", contact_name="Meena", email="new@lakshmi.example")
    assert s["name"] == "Banjara Store" and s["status"] == "READY" and p.asked == asked


@case("a partner is down: asked again by itself, later and later; staff are told only when it stays down")
async def _(w, p):
    p.sr_fails, p.it_fails = ShiprocketUnavailableError("Unable to reach Shiprocket"), ValueError("Pincode is not serviceable for pickup")
    await send(w)
    assert await w.issues("store-setup") == []
    asked = p.asked
    await later(w, minutes=14)
    assert p.asked == asked  # not yet
    for n in range(3):
        await later(w, hours=3)
    told = await w.issues("store-setup")
    assert len(told) == 1 and "Unable to reach" in told[0]["message"] and "lakshmi, Main Store" in told[0]["message"], told
    assert (await store(w))["status"] == "IN_PROGRESS"
    p.sr_fails = p.it_fails = None
    p.verified_at_once = True
    await later(w, hours=9)
    assert (await store(w))["status"] == "READY" and await w.issues("store-setup") == [] and len(p.sr) == len(p.it) == 1


@case("Shiprocket took it and the answer was lost: taken over, not registered twice")
async def _(w, p):
    p.sr_lost = True
    await send(w)
    assert len(p.sr) == 1
    next(iter(p.sr.values()))["verified"] = True
    await later(w, minutes=16)
    assert len(p.sr) == 1 and (await link(w))["shiprocket_location"] == next(iter(p.sr)) and len(p.it) == 1


@case("the server stops while registering: taken up after the restart")
async def _(w, p):
    real, p.shiprocket_names = p.shiprocket_names, None
    async def dies():
        raise SystemExit
    p.shiprocket_names = dies
    try:
        await send(w)
    except BaseException:
        pass
    p.shiprocket_names = real
    await store_service.work()
    assert p.sr == {}  # somebody might still be at it
    await later(w, minutes=11)
    assert len(p.sr) == len(p.it) == 1


@case("a refusal goes to staff, once; they ask the shop, and its correction starts over without a second registration")
async def _(w, p):
    p.sr_fails = ShiprocketAPIError(422, "The phone number is not valid")
    p.match = False
    await send(w)
    await later(w, hours=10)
    rows = await todo(w)
    assert len(rows) == 1 and "phone number is not valid" in rows[0]["todo"] and "no city called" in rows[0]["todo"] and rows[0]["can_retry"], rows
    assert len(await w.issues("store-setup")) == 1
    s = await w.post(f"/staff/stores/{rows[0]['id']}/ask-shop", {"by": "Asha", "reason": "This phone number does not work. Give another one."})
    assert s["todo"] is None and await w.issues("store-setup") == [] and await todo(w) == []
    s = await store(w)
    assert s["status"] == "ACTION_NEEDED" and s["message"] == "This phone number does not work. Give another one.", s
    asked = p.asked
    await send(w)  # the same again: still the shop's turn
    await later(w, hours=10)
    assert p.asked == asked and (await store(w))["status"] == "ACTION_NEEDED"
    p.sr_fails, p.match, p.verified_at_once = None, True, True
    assert (await send(w, phone="9123456780"))["status"] == "IN_PROGRESS"
    assert (await store(w))["status"] == "READY" and len(p.sr) == len(p.it) == 1


@case("the email was what a partner refused: correcting only that asks again")
async def _(w, p):
    p.sr_fails = ShiprocketAPIError(422, "The email is not valid")
    await send(w)
    p.sr_fails, p.verified_at_once = None, True
    await send(w, email="right@lakshmi.example")
    assert next(iter(p.sr.values()))["email"] == "right@lakshmi.example" and len(p.it) == 1 and (await store(w))["status"] == "READY"


@case("staff: try again, choose iThink's city, phone is verified, ask now; and what each is refused for")
async def _(w, p):
    p.match = False
    await send(w)
    row = (await todo(w))[0]
    page = f"/staff/stores/{row['id']}"
    assert row["phone_unverified"] and "press Phone is verified" in row["todo"]
    row = await w.post(f"{page}/retry", {"by": "Asha", "ithink_state_id": 1, "ithink_city_id": 2})
    assert p.it[901]["ids"] == (1, 2) and len(p.sr) == 1 and not row["can_retry"], row
    row = await w.post(f"{page}/phone-verified", {"by": "Asha"})
    assert row["status"] == "READY" and row["todo"] is None and (await link(w))["shiprocket_location"]
    await w.post(f"{page}/phone-verified", {"by": "Asha"}, expect=409)
    await w.post(f"{page}/ask-shop", {"by": "Asha", "reason": "Wrong"}, expect=409)  # in use already
    p.approve()
    row = await w.post(f"{page}/refresh", {"by": "Asha"})
    assert row["partners"]["ithink"]["ready"] and (await link(w))["ithink_warehouse_id"] == 901
    await w.post("/staff/stores/9999/retry", {"by": "Asha"}, expect=404)
    assert [len((await w.get("/staff/stores", show=s))["stores"]) for s in ("todo", "waiting", "ready", "all")] == [0, 0, 1, 1]


@case("linked by hand: it is ready and not registered again, unless it moves; and by hand stays the way out")
async def _(w, p):
    by_hand = {"name": "Main Store", "postcode": "500034", "shiprocket_location": "Old name", "ithink_warehouse_id": 77}
    await w.post("/inventory/shops/lakshmi/pickups/main", by_hand, method="PUT")
    assert (await store(w))["status"] == "READY"  # before its details were ever sent
    assert (await send(w))["status"] == "READY"
    await later(w, hours=5)
    assert p.asked == 0 and (await link(w))["shiprocket_location"] == "Old name"
    s = await send(w, **MOVED)
    assert s["status"] == "READY" and s["changing"] and len(p.sr) == 1 and (await link(w))["shiprocket_location"] == "Old name"
    await w.post("/inventory/shops/lakshmi/pickups/main", {**by_hand, "postcode": "520001", "shiprocket_location": "By hand"}, method="PUT")
    s = await store(w)
    assert s["status"] == "READY" and not s["changing"] and await todo(w) == [], s
    p.approve()
    await later(w, hours=5)
    assert (await link(w))["shiprocket_location"] == "By hand" and len(p.sr) == 1
    # Linked by hand for another PIN code than the shop now sends: that is another place.
    await w.post("/inventory/shops/rani/pickups/main", {**by_hand, "postcode": "110001"}, method="PUT")
    s = await send(w, shop="rani")
    assert s["changing"] and len(p.sr) == 2


@case("a store is closed: not used any more; opened again, its address is not registered twice")
async def _(w, p):
    p.verified_at_once = True
    await send(w)
    assert (await w.post("/inventory/shops/lakshmi/stores/main", method="DELETE")) == {"location_id": "main", "closed": True}
    await w.post("/inventory/shops/lakshmi/stores/main", method="DELETE")  # twice
    await w.post("/inventory/shops/lakshmi/stores/never", method="DELETE")
    assert await w.get("/inventory/shops/lakshmi/stores") == [] and await link(w) is None
    await later(w, hours=5)
    assert await link(w) is None
    assert (await send(w))["status"] == "READY" and len(p.sr) == len(p.it) == 1


@case("from a packed parcel to a courier: prices wait for the store, then book from it")
async def _(w, p):
    shop = "lakshmi"
    await send(w, store="84ab")
    await w.send(shop, "st-1", choose_courier=True)
    page = f"/inventory/shops/{shop}/parcels/st-1"
    assert "setting up courier pickups" in await w.get_fails(f"{page}/prices", 409)
    p.approve()
    await later(w)
    options = (await w.get(f"{page}/prices"))["options"]
    assert [o["courier_name"] for o in options] == ["Delhivery Surface"]
    assert (await w.post(f"{page}/book", {"price_id": options[0]["price_id"], "by": "Ravi"}))["state"] == "BOOKED"
    assert next(iter(w.couriers.orders.values()))["request"].pickup.ithink_warehouse_id == 901


# ================= A boutique =================

ADDRESS = {"contact_name": "Jyoti", "phone": "9876543210", "email": "studio@rani.example", "address": "Shop 12, Road No 3", "city": "Hyderabad",
           "state": "Telangana", "pincode": "500034"}


async def boutique(w):
    await w.post("/boutiques/rani", {"name": "Rani Boutique"}, method="PUT")
    return "/boutiques/rani/pickups"


@case("boutique: a new address needs no approval and is registered by itself; a new version replaces it when ready")
async def _(w, p):
    page = await boutique(w)
    assert (await w.post(page, ADDRESS))["status"] == "VERIFYING"
    one = (await w.get(page))[0]
    assert one["status"] == "READY" and one["is_default"] and next(iter(p.sr)).startswith("SCZ-") and len(p.it) == 1, one
    new = await w.post(f"{page}/{one['id']}", {"address": "Plot 7, Beach Road"}, method="PATCH")
    assert new["replaces_id"] == one["id"] and len(p.sr) == 2
    rows = await w.get(page)
    assert [r["address"] for r in rows] == ["Plot 7, Beach Road"] and rows[0]["is_default"], rows


@case("boutique: switched off, staff approve as before; switched on, those waiting go by themselves")
async def _(w, p):
    await switch(w, False)
    page = await boutique(w)
    assert (await w.post(page, ADDRESS))["status"] == "PENDING_APPROVAL"
    await later(w, hours=1)
    assert p.asked == 0 and (await w.get(page))[0]["status"] == "PENDING_APPROVAL"
    await switch(w, True)
    await later(w)
    assert (await w.get(page))[0]["status"] == "READY" and len(p.sr) == 1


@case("boutique: a partner is down, asked again by itself; refused, staff refuse it with a reason and the correction starts over")
async def _(w, p):
    p.sr_fails = ShiprocketUnavailableError("Unable to reach Shiprocket")
    page = await boutique(w)
    await w.post(page, ADDRESS)
    assert (await w.get(page))[0]["status"] == "VERIFYING"
    p.sr_fails = None
    await later(w, minutes=16)
    assert (await w.get(page))[0]["status"] == "READY" and len(p.sr) == len(p.it) == 1
    p.sr_fails, p.it_fails = ShiprocketAPIError(422, "Bad phone"), ValueError("Bad phone")
    two = await w.post(page, {**ADDRESS, "phone": "9123456780"})
    await w.post(f"/staff/pickups/{two['id']}/reject", {"by": "Asha", "reason": "The phone number does not work"})
    assert next(r for r in await w.get(page) if r["id"] == two["id"])["reject_reason"] == "The phone number does not work"
    p.sr_fails = p.it_fails = None
    fixed = await w.post(f"{page}/{two['id']}", {"phone": "9000000001"}, method="PATCH")
    assert fixed["id"] == two["id"] and next(r for r in await w.get(page) if r["id"] == two["id"])["status"] == "READY"


@case("boutique: a correction of an address a partner already has is a new registration, never the old address")
async def _(w, p):
    page = await boutique(w)
    one = await w.post(page, ADDRESS)
    p.sr_fails = ShiprocketAPIError(422, "Not now")  # only iThink takes the next one, and has not approved it
    await w.post(f"{page}/{one['id']}", {"address": "Plot 7, Beach Road"}, method="PATCH")
    await w.post(f"{page}/{one['id']}", {"address": "Plot 9, Beach Road"}, method="PATCH")
    p.sr_fails = None
    p.approve()
    await later(w)
    ready = [r for r in await w.get(page) if r["status"] == "READY"]
    assert [r["address"] for r in ready] == ["Plot 9, Beach Road"], ready
    assert [v["address"] for v in p.it.values()] == ["Shop 12, Road No 3", "Plot 7, Beach Road", "Plot 9, Beach Road"]
    assert (await w.get("/boutiques/rani/booking-pickup"))["ithink_warehouse_id"] == 903


# ================= At the same moment =================

@case("the same store sent ten times at once: registered once", only_postgres=True)
async def _(w, p):
    p.slow = .05
    for n in range(4):
        answers = await asyncio.gather(*(w.c.put(f"/api/v1/inventory/shops/lakshmi/stores/s{n}", json={**HOME, "name": f"Store {n}"}) for _ in range(10)))
        assert {r.status_code for r in answers} == {200}, [r.text for r in answers]
        assert len(p.sr) == len(p.it) == n + 1, p.sr


@case("two addresses, the round and a close at once: one address in use, and the link is that one", only_postgres=True)
async def _(w, p):
    p.slow, p.verified_at_once = .02, True
    for n in range(5):
        path = f"/api/v1/inventory/shops/lakshmi/stores/t{n}"
        await asyncio.gather(w.c.put(path, json=HOME), w.c.put(path, json=MOVED), store_service.work(), w.c.put(path, json=HOME))
        await later(w, minutes=30)
        live = [s for s in (await w.get("/staff/stores", show="all"))["stores"] if s["location_id"] == f"t{n}"]
        assert len([s for s in live if s["status"] == "READY"]) == 1, live
        ready = next(s for s in live if s["status"] == "READY")
        assert (await link(w, store=f"t{n}"))["postcode"] == ready["pincode"]
        await asyncio.gather(w.c.put(path, json=MOVED), w.c.delete(path))
        s = [x for x in await w.get("/inventory/shops/lakshmi/stores") if x["location_id"] == f"t{n}"]
        assert bool(s) == bool(await link(w, store=f"t{n}")), s


async def run_tests(only=None):
    url = os.environ.get("WALLET_TEST_DATABASE_URL")
    engine = db.build_engine(url) if url else create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    print(f"Database: {engine.url.render_as_string(hide_password=True)}\n")
    pickups, couriers, inventory = FakePickups(), FakeCouriers(), FakeInventory()
    real = store_service.partners, boutique_service.partners, inventory_service.logistics, inventory_service.booking.partners, settings.INVENTORY_EVENTS_SECRET
    store_service.partners = boutique_service.partners = pickups
    inventory_service.logistics = inventory_service.booking.partners = couriers
    settings.INVENTORY_EVENTS_SECRET = SecretStr(SECRET)
    from src.inventory_app import partners

    async def after_booking(provider, booking, request_pickup=True):
        return {"label_url": None, "problem": None}
    kept, partners.after_booking = partners.after_booking, after_booking
    failed, tests = [], TESTS + (TOGETHER if url else [])
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client:
            for title, test in tests:
                if only and only not in title:
                    continue
                await db.create_tables()
                async with engine.begin() as conn:
                    await conn.run_sync(db.metadata.drop_all)
                await db.create_tables()
                pickups.reset()
                couriers.reset()
                try:
                    w = World(client, couriers, inventory, engine)
                    await switch(w, True)
                    await test(w, pickups)
                    print(f"OK    {title}")
                except Exception as exc:
                    failed.append(title)
                    import traceback
                    where = [f for f in traceback.extract_tb(exc.__traceback__) if "test_store_registration" in f.filename][-1]
                    print(f"FAIL  {title}\n      line {where.lineno}: {where.line}\n      {exc.__class__.__name__}: {str(exc)[:700]}")
    finally:
        (store_service.partners, boutique_service.partners, inventory_service.logistics, inventory_service.booking.partners,
         settings.INVENTORY_EVENTS_SECRET) = real
        partners.after_booking = kept
        await db.close_engine()
    if failed:
        print(f"\n{len(failed)} of {len(tests)} FAILED")
        sys.exit(1)
    print(f"\n>>> ALL {len(tests)} TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    asyncio.run(run_tests(sys.argv[1] if len(sys.argv) > 1 else None))
