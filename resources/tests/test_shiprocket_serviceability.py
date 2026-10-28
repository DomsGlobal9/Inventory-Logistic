import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_serviceability_app.controller import shiprocket_serviceability_controller
from src.shiprocket_app.shiprocket_serviceability_app.services import ShiprocketServiceabilityService

URL = "/api/v1/shiprocket/serviceability"

SAMPLE = {
    "currency": "INR",
    "status": 200,
    "data": {
        "available_courier_companies": [
            {"courier_company_id": 225, "courier_name": "India Post Surface", "rate": 123.9, "freight_charge": 123.9,
             "cod": 1, "estimated_delivery_days": "8", "etd": "Jul 05, 2024", "etd_hours": 184, "is_surface": True,
             "blocked": 0, "rating": 4.4},
            {"courier_company_id": 43, "courier_name": "Delhivery Surface", "rate": 54, "freight_charge": 54,
             "cod": 1, "estimated_delivery_days": "4", "etd": "Jul 01, 2024", "etd_hours": 91, "is_surface": True,
             "blocked": 0, "rating": 4.9},
            {"courier_company_id": 99, "courier_name": "Bluedart Air", "rate": "150.5", "freight_charge": 150.5,
             "cod": 0, "estimated_delivery_days": "2", "etd": "Jun 29, 2024", "etd_hours": 40, "is_surface": False,
             "blocked": 0, "rating": 4.7},
        ],
        "blocked_courier_companies": [
            {"courier_company_id": 33, "courier_name": "Xpressbees Air", "block_reason": "Operational Issues"}
        ],
        "recommended_courier_company_id": 43,
    },
}


class FakeRepository:
    def __init__(self, response=None, error=None):
        self.response = SAMPLE if response is None else response
        self.error = error
        self.params = None

    async def check_serviceability(self, params):
        self.params = params
        if self.error:
            raise self.error
        return self.response


def use_fake(**kwargs) -> FakeRepository:
    repo = FakeRepository(**kwargs)
    shiprocket_serviceability_controller.service = ShiprocketServiceabilityService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real_service = shiprocket_serviceability_controller.service
    try:
        print("=== TEST 1: couriers sorted cheapest first, with cheapest / fastest / recommended ===")
        repo = use_fake()
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": "false", "weight": 0.5})
        body = r.json()
        print(f"Status: {r.status_code}, couriers: {[(c['courier_name'], c['rate']) for c in body['couriers']]}")
        print(f"cheapest: {body['cheapest_courier_id']}, fastest: {body['fastest_courier_id']}, recommended: {body['recommended_courier_id']}")
        assert r.status_code == 200 and body["serviceable"] is True and body["total_couriers"] == 3
        assert [c["courier_company_id"] for c in body["couriers"]] == [43, 225, 99]
        assert body["cheapest_courier_id"] == 43 and body["fastest_courier_id"] == 99 and body["recommended_courier_id"] == 43
        assert body["couriers"][0]["is_recommended"] is True and body["couriers"][2]["mode"] == "Air"
        assert body["couriers"][2]["rate"] == 150.5 and body["couriers"][0]["estimated_delivery_days"] == 4
        assert body["blocked_couriers"][0]["courier_name"] == "Xpressbees Air"

        print("\n=== TEST 2: parameters converted for Shiprocket ===")
        print(f"Sent: {repo.params}")
        assert repo.params == {"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": 0, "weight": 0.5}
        repo = use_fake()
        await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": "true",
                                      "weight": 1, "is_return": "true", "declared_value": 999, "mode": "Air"})
        print(f"Sent (return): {repo.params}")
        assert repo.params["cod"] == 1 and repo.params["is_return"] == 1 and repo.params["mode"] == "Air"
        assert "qc_check" not in repo.params

        print("\n=== TEST 3: missing cod/weight and no order_id -> 422 before calling Shiprocket ===")
        repo = use_fake()
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001"})
        print(f"Status: {r.status_code}, msg: {r.json()['detail'][0]['msg']}")
        assert r.status_code == 422 and repo.params is None

        print("\n=== TEST 4: is_return without declared_value / bad PIN -> 422 ===")
        r1 = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": 0, "weight": 1, "is_return": 1})
        r2 = await client.get(URL, params={"pickup_postcode": "5001", "delivery_postcode": "560001", "cod": 0, "weight": 1})
        print(f"Status: {r1.status_code}, {r2.status_code}")
        assert r1.status_code == 422 and r2.status_code == 422

        print("\n=== TEST 5: order_id only is accepted ===")
        repo = use_fake()
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "order_id": 123456})
        print(f"Status: {r.status_code}, sent: {repo.params}")
        assert r.status_code == 200 and repo.params["order_id"] == 123456 and "cod" not in repo.params

        print("\n=== TEST 6: HTTP 200 with body status 404 ===")
        use_fake(response={"status": 404, "message": "Order does not exist!"})
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "order_id": 1})
        print(f"With order_id -> Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 404
        use_fake(response={"status": 404, "message": "Delivery postcode not serviceable"})
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "999999", "cod": 0, "weight": 1})
        print(f"By PIN codes -> Status: {r.status_code}, serviceable: {r.json()['serviceable']}, message: {r.json()['message']}")
        assert r.status_code == 200 and r.json()["serviceable"] is False

        print("\n=== TEST 7: no couriers in data -> serviceable false ===")
        use_fake(response={"status": 200, "data": {"available_courier_companies": [], "blocked_courier_companies": []}})
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": 1, "weight": 1})
        print(f"Status: {r.status_code}, serviceable: {r.json()['serviceable']}")
        assert r.status_code == 200 and r.json()["serviceable"] is False and r.json()["total_couriers"] == 0

        print("\n=== TEST 8: Shiprocket 422 passed through ===")
        use_fake(error=ShiprocketAPIError(422, "Required field missing", {"errors": {"weight": ["The weight field is required."]}}))
        r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": 1, "weight": 1})
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 422 and "weight" in r.json()["detail"]["errors"]
    finally:
        shiprocket_serviceability_controller.service = real_service


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    if not settings.USEREMAIL or not settings.USERPASSWORD.get_secret_value():
        print("Skipped: USEREMAIL / USERPASSWORD not set in .env")
        return

    print("=== LIVE 1: 500001 (Hyderabad) -> 560001 (Bengaluru), prepaid, 0.5 kg ===")
    r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": "false", "weight": 0.5})
    body = r.json()
    print(f"Status: {r.status_code}")
    if r.status_code != 200:
        print(f"Detail: {body.get('detail')}")
    assert r.status_code == 200
    print(f"Serviceable: {body['serviceable']}, couriers: {body['total_couriers']}, "
          f"recommended: {body['recommended_courier_id']}, cheapest: {body['cheapest_courier_id']}, fastest: {body['fastest_courier_id']}")
    for c in body["couriers"][:5]:
        print(f"  - {c['courier_name']} (id {c['courier_company_id']}): Rs {c['rate']}, {c['estimated_delivery_days']} days, {c['mode']}")

    print("\n=== LIVE 2: same route, Cash on Delivery ===")
    r = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560001", "cod": "true", "weight": 0.5})
    body = r.json()
    print(f"Status: {r.status_code}, serviceable: {body.get('serviceable')}, couriers: {body.get('total_couriers')}")
    assert r.status_code == 200

    await client.post("/api/v1/shiprocket/auth/logout")


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await run_offline_tests(client)
        if "--live" in sys.argv:
            await run_live_tests(client)
        else:
            print("\n(Live Shiprocket tests skipped; run with --live to include them)")

    await shiprocket_http.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
