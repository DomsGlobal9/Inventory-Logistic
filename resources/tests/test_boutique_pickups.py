"""Boutiques' pickup addresses, offline: an in-memory database and fake partners. Nothing is sent
to Shiprocket or iThink.

    python resources/tests/test_boutique_pickups.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.boutique_app import models  # noqa: F401  (registers the tables)
from src.boutique_app.partners import PickupMatchError
from src.boutique_app.services import boutique_service
from src.core import db
from src.main import app

API = "/api/v1"
ADDRESS = {
    "label": "Main store", "contact_name": "Jyoti", "phone": "9876543210", "email": "studio@lakshmi.example",
    "address": "Shop 12, Road No 3, Banjara Hills", "city": "Hyderabad", "state": "Telangana", "pincode": "500034",
}
PARTNER_WORDS = ("shiprocket", "ithink", "warehouse", "partner", "problem")


class FakePartners:
    def __init__(self):
        self.taken = set()
        self.shiprocket_added = []
        self.ithink_added = []
        self.fail_shiprocket = None
        self.match = True
        self.ithink_answer = "pending"

    async def shiprocket_names(self):
        return set(self.taken)

    async def add_shiprocket(self, name, pickup):
        if self.fail_shiprocket:
            raise ValueError(self.fail_shiprocket)
        self.shiprocket_added.append((name, pickup["address"]))
        self.taken.add(name.lower())
        return {"pickup_location": name, "phone_verified": False}

    async def ithink_ids(self, state, city, others=()):
        if not self.match:
            raise PickupMatchError(f"iThink has no city called '{city}'")
        return 36, 4492

    async def add_ithink(self, company, pickup, state_id, city_id):
        self.ithink_added.append((company, state_id, city_id, pickup["address"]))
        return 900 + len(self.ithink_added)

    async def ithink_status(self, warehouse_id):
        return self.ithink_answer


def no_partner_in(body):
    text = str(body).lower()
    assert not any(word in text for word in PARTNER_WORDS), f"a boutique answer names a partner: {body}"


async def run_tests():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    async with engine.begin() as conn:
        await conn.run_sync(db.metadata.create_all)
    fake = FakePartners()
    real_partners, boutique_service.partners = boutique_service.partners, fake
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            print("=== TEST 1: a boutique adds an address: it waits for Scaleezy, and names no partner ===")
            assert (await c.put(f"{API}/boutiques/7", json={"name": "Lakshmi Boutique"})).status_code == 200
            assert (await c.put(f"{API}/boutiques/9", json={"name": "Sarala Boutique"})).status_code == 200
            r = await c.post(f"{API}/boutiques/7/pickups", json=ADDRESS)
            assert r.status_code == 201, r.text
            first = r.json()
            assert first["status"] == "PENDING_APPROVAL" and first["is_default"] is False
            no_partner_in(first)
            r = await c.get(f"{API}/boutiques/7/booking-pickup")
            assert r.status_code == 409
            assert fake.shiprocket_added == [] and fake.ithink_added == []
            print("OK")

            print("\n=== TEST 2: another boutique cannot see or touch it ===")
            assert (await c.get(f"{API}/boutiques/9/pickups")).json() == []
            assert (await c.patch(f"{API}/boutiques/9/pickups/{first['id']}", json={"city": "Pune"})).status_code == 404
            assert (await c.delete(f"{API}/boutiques/9/pickups/{first['id']}")).status_code == 404
            assert (await c.get(f"{API}/boutiques/9/booking-pickup", params={"pickup_id": first["id"]})).status_code == 404
            assert (await c.post(f"{API}/boutiques/404/pickups", json=ADDRESS)).status_code == 404
            print("OK")

            print("\n=== TEST 3: staff reject it; the boutique sees why, edits, and it waits again ===")
            r = await c.get(f"{API}/staff/pickups", params={"status": "PENDING_APPROVAL"})
            assert r.json()["total"] == 1 and r.json()["pickups"][0]["boutique_name"] == "Lakshmi Boutique"
            r = await c.post(f"{API}/staff/pickups/{first['id']}/reject", json={"by": "ops@scaleezy", "reason": "Add the shop number"})
            assert r.status_code == 200 and r.json()["status"] == "REJECTED"
            row = (await c.get(f"{API}/boutiques/7/pickups")).json()[0]
            assert row["reject_reason"] == "Add the shop number"
            r = await c.patch(f"{API}/boutiques/7/pickups/{first['id']}", json={"address": "Shop 12A, Road No 3, Banjara Hills"})
            assert r.json()["status"] == "PENDING_APPROVAL" and r.json()["reject_reason"] is None
            assert (await c.post(f"{API}/staff/pickups/{first['id']}/reject", json={"by": "x", "reason": "   "})).status_code == 422
            print("OK")

            print("\n=== TEST 4: staff approve: registered with both partners, ready, default ===")
            r = await c.post(f"{API}/staff/pickups/{first['id']}/approve", json={"by": "ops@scaleezy"})
            assert r.status_code == 200, r.text
            staff = r.json()
            assert staff["status"] == "READY" and staff["is_default"] is True
            assert staff["shiprocket_location"] == f"SCZ-{first['id']} Lakshmi Boutique"
            assert staff["ithink_warehouse_id"] == 901 and staff["ithink_status"] == "pending"
            assert staff["partners"]["shiprocket"]["ready"] is True
            assert staff["partners"]["ithink"]["detail"] == "Waiting for iThink's approval"
            assert fake.ithink_added[0][:3] == (f"Lakshmi Boutique (SCZ-{first['id']})", 36, 4492)
            row = (await c.get(f"{API}/boutiques/7/pickups")).json()[0]
            no_partner_in(row)
            assert row["status"] == "READY" and row["is_default"] is True
            r = await c.get(f"{API}/boutiques/7/booking-pickup")
            assert r.json() == {"pickup_id": first["id"], "postcode": "500034",
                                "shiprocket_location": f"SCZ-{first['id']} Lakshmi Boutique", "ithink_warehouse_id": None}
            assert (await c.post(f"{API}/staff/pickups/{first['id']}/approve", json={"by": "x"})).status_code == 409
            print(f"OK: {staff['shiprocket_location']}, iThink warehouse {staff['ithink_warehouse_id']} waiting")

            print("\n=== TEST 5: iThink approves later: the background check picks it up ===")
            fake.ithink_answer = "approved"
            assert await boutique_service.refresh_waiting() == 1
            r = await c.get(f"{API}/boutiques/7/booking-pickup")
            assert r.json()["ithink_warehouse_id"] == 901
            assert await boutique_service.refresh_waiting() == 0  # nothing left waiting
            print("OK")

            print("\n=== TEST 6: a new contact name keeps the pickup; a new address makes a new version ===")
            r = await c.patch(f"{API}/boutiques/7/pickups/{first['id']}", json={"contact_name": "Jyoti R"})
            assert r.json()["id"] == first["id"] and r.json()["status"] == "READY"
            r = await c.patch(f"{API}/boutiques/7/pickups/{first['id']}", json={"address": "Plot 4, Jubilee Hills"})
            new = r.json()
            assert new["id"] != first["id"] and new["replaces_id"] == first["id"] and new["status"] == "PENDING_APPROVAL"
            assert new["contact_name"] == "Jyoti R" and new["city"] == "Hyderabad"
            # Edited again before approval: the same waiting version, not a third.
            r = await c.patch(f"{API}/boutiques/7/pickups/{first['id']}", json={"address": "Plot 5, Jubilee Hills"})
            assert r.json()["id"] == new["id"] and r.json()["address"] == "Plot 5, Jubilee Hills"
            # The old one still books.
            assert (await c.get(f"{API}/boutiques/7/booking-pickup")).json()["pickup_id"] == first["id"]
            print("OK")

            print("\n=== TEST 7: the new version is approved: it takes over, the old one retires ===")
            fake.ithink_answer = "pending"
            r = await c.post(f"{API}/staff/pickups/{new['id']}/approve", json={"by": "ops@scaleezy"})
            assert r.json()["status"] == "READY" and r.json()["is_default"] is True
            assert fake.shiprocket_added[-1] == (f"SCZ-{new['id']} Lakshmi Boutique", "Plot 5, Jubilee Hills")
            rows = (await c.get(f"{API}/boutiques/7/pickups")).json()
            assert [p["id"] for p in rows] == [new["id"]]
            old = (await c.get(f"{API}/staff/pickups/{first['id']}")).json()
            assert old["status"] == "RETIRED" and old["is_default"] is False
            assert (await c.get(f"{API}/boutiques/7/booking-pickup")).json()["pickup_id"] == new["id"]
            assert (await c.patch(f"{API}/boutiques/7/pickups/{first['id']}", json={"city": "Pune"})).status_code == 409
            print("OK")

            print("\n=== TEST 8: a partner refusing is noted for staff; retry once fixed ===")
            second = (await c.post(f"{API}/boutiques/7/pickups", json={**ADDRESS, "label": "Workshop", "city": "Secunderabad"})).json()
            fake.fail_shiprocket = "Address is too short"
            fake.match = False
            r = await c.post(f"{API}/staff/pickups/{second['id']}/approve", json={"by": "ops@scaleezy"})
            staff = r.json()
            assert staff["status"] == "VERIFYING"
            assert "Shiprocket: Address is too short" in staff["problem"] and "iThink: iThink has no city" in staff["problem"]
            boutique_row = next(p for p in (await c.get(f"{API}/boutiques/7/pickups")).json() if p["id"] == second["id"])
            no_partner_in(boutique_row)
            fake.fail_shiprocket = None
            r = await c.post(f"{API}/staff/pickups/{second['id']}/retry", json={"ithink_state_id": 36, "ithink_city_id": 4500})
            staff = r.json()
            assert staff["status"] == "READY" and staff["problem"] is None and fake.ithink_added[-1][1:3] == (36, 4500)
            assert staff["is_default"] is False  # the boutique already has a default
            fake.match = True
            print("OK")

            print("\n=== TEST 9: defaults and removing ===")
            r = await c.post(f"{API}/boutiques/7/pickups/{second['id']}/default")
            assert r.json()["is_default"] is True
            rows = (await c.get(f"{API}/boutiques/7/pickups")).json()
            assert [p["id"] for p in rows if p["is_default"]] == [second["id"]]
            waiting = (await c.post(f"{API}/boutiques/7/pickups", json={**ADDRESS, "label": "Pop-up"})).json()
            assert (await c.post(f"{API}/boutiques/7/pickups/{waiting['id']}/default")).status_code == 409
            assert (await c.delete(f"{API}/boutiques/7/pickups/{second['id']}")).status_code == 204
            assert (await c.get(f"{API}/boutiques/7/booking-pickup")).status_code == 409  # no default now
            assert (await c.get(f"{API}/boutiques/7/booking-pickup", params={"pickup_id": new["id"]})).status_code == 200
            print("OK")

            print("\n=== TEST 10: a name already on the Shiprocket account gets a suffix ===")
            third = (await c.post(f"{API}/boutiques/9/pickups", json={**ADDRESS, "contact_name": "Sarala"})).json()
            fake.taken.add(f"scz-{third['id']} sarala boutique")
            r = await c.post(f"{API}/staff/pickups/{third['id']}/approve", json={"by": "ops@scaleezy"})
            assert r.json()["shiprocket_location"] == f"SCZ-{third['id']} Sarala Boutique-2"
            print(f"OK: {r.json()['shiprocket_location']}")

            print("\n=== TEST 11: importing a pickup the CRM registered itself sends nothing ===")
            before = (len(fake.shiprocket_added), len(fake.ithink_added))
            r = await c.post(f"{API}/staff/boutiques/12/pickups/import", json={
                **ADDRESS, "boutique_name": "Old Boutique", "is_default": True, "by": "migration",
                "shiprocket_location": "Old Boutique 500034", "ithink_warehouse_id": 77, "ithink_status": "approved"})
            assert r.status_code == 201, r.text
            assert r.json()["status"] == "READY" and r.json()["is_default"] is True
            assert (len(fake.shiprocket_added), len(fake.ithink_added)) == before
            r = await c.get(f"{API}/boutiques/12/booking-pickup")
            assert r.json()["shiprocket_location"] == "Old Boutique 500034" and r.json()["ithink_warehouse_id"] == 77
            print("OK")

            print("\n=== TEST 12: bad input is refused before anything is stored ===")
            for bad in ({"phone": "+91 98765"}, {"pincode": "5000"}, {"email": "nope"}, {"address": "x" * 81}):
                assert (await c.post(f"{API}/boutiques/7/pickups", json={**ADDRESS, **bad})).status_code == 422, bad
            assert (await c.patch(f"{API}/boutiques/7/pickups/{new['id']}", json={"city": None})).status_code == 422
            assert (await c.put(f"{API}/boutiques/bad id", json={"name": "x"})).status_code in (404, 422)
            print("OK")
    finally:
        boutique_service.partners = real_partners
        await engine.dispose()

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
