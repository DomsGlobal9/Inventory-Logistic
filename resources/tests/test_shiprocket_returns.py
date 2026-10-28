import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_returns_app.controller import shiprocket_returns_controller
from src.shiprocket_app.shiprocket_returns_app.services import ShiprocketReturnsService

URL = "/api/v1/shiprocket/returns"

CUSTOMER = {"first_name": "Ananya", "last_name": "Rao", "address": "Flat 402, Lake View Apartments", "city": "Bengaluru",
            "state": "Karnataka", "pincode": "560038", "email": "ananya@example.com", "phone": "9876543210"}
BOUTIQUE = {"first_name": "Scaleezy Boutique", "address": "Plot No 1, Road No 1", "city": "Hyderabad",
            "state": "Telangana", "pincode": "500001", "phone": "8142424642"}
RETURN = {
    "channel_order_id": "RET-SCZ-1001",
    "order_date": "2026-10-28T11:00:00",
    "customer": CUSTOMER,
    "return_to": BOUTIQUE,
    "items": [{"name": "Silk Saree - Maroon", "units": 1, "selling_price": 2499, "return_reason": "Size not as expected"}],
    "total_discount": 99,
    "length": 30, "breadth": 25, "height": 5, "weight": 0.8,
}


class FakeRepository:
    def __init__(self, create_error=None):
        self.create_error = create_error
        self.sent = None
        self.params = None

    async def create_return(self, payload):
        self.sent = payload
        if self.create_error:
            raise self.create_error
        return {"order_id": 170872392, "shipment_id": 170411259, "status": "RETURN PENDING", "status_code": 21}

    async def list_returns(self, params):
        self.params = params
        return {"data": [{"id": 16525924, "channel_order_id": "997119978", "customer_name": "Jax Doe", "total": "10.00",
                          "status": "RETURN PENDING", "status_code": 21, "products": [{"name": "Tennis Ball", "channel_sku": "ball123", "quantity": 1}]}],
                "meta": {"pagination": {"total": 1, "count": 1, "per_page": 20, "current_page": 1, "total_pages": 1}}}


def use_fake(**kwargs) -> FakeRepository:
    repo = FakeRepository(**kwargs)
    shiprocket_returns_controller.service = ShiprocketReturnsService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real = shiprocket_returns_controller.service
    try:
        print("=== TEST 1: create return -> Shiprocket payload (customer = pickup_*, boutique = shipping_*) ===")
        repo = use_fake()
        r = await client.post(URL, json=RETURN)
        body, sent = r.json(), repo.sent
        print(f"Status: {r.status_code}, body: {body}")
        assert r.status_code == 201 and body["order_id"] == 170872392 and body["status"] == "RETURN PENDING"
        assert sent["order_id"] == "RET-SCZ-1001" and sent["order_date"] == "2026-10-28 11:00"
        assert sent["pickup_customer_name"] == "Ananya" and sent["pickup_pincode"] == "560038"
        assert sent["shipping_customer_name"] == "Scaleezy Boutique" and sent["shipping_pincode"] == "500001"
        assert "shipping_email" not in sent and sent["payment_method"] == "PREPAID"
        assert sent["order_items"][0] == {"name": "Silk Saree - Maroon", "units": 1, "selling_price": 2499,
                                          "return_reason": "Size not as expected", "sku": "SILK-SAREE-MAROON"}
        assert sent["sub_total"] == 2400 == body["sub_total"]

        print("\n=== TEST 2: validation before calling Shiprocket ===")
        repo = use_fake()
        r = await client.post(URL, json={**RETURN, "customer": {**CUSTOMER, "email": None}})
        r2 = await client.post(URL, json={**RETURN, "items": [], "return_to": {**BOUTIQUE, "pincode": "123"}})
        print(f"No customer email -> {r.status_code}; bad items/PIN -> {r2.status_code}")
        assert r.status_code == 422 and r2.status_code == 422 and repo.sent is None

        print("\n=== TEST 3: Shiprocket 422 passed through ===")
        use_fake(create_error=ShiprocketAPIError(422, "Oops! Invalid Data.", {"errors": {"order_id": ["The order id has already been taken."]}}))
        r = await client.post(URL, json=RETURN)
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 422 and "order_id" in r.json()["detail"]["errors"]

        print("\n=== TEST 4: list returns ===")
        repo = use_fake()
        r = await client.get(URL, params={"from_date": "2026-10-01"})
        body = r.json()
        print(f"Status: {r.status_code}, sent: {repo.params}, first: {body['returns'][0]['channel_order_id']} {body['returns'][0]['status']}")
        assert r.status_code == 200 and repo.params == {"page": 1, "per_page": 20, "from": "2026-10-01"}
        assert body["returns"][0]["total"] == 10.0 and body["returns"][0]["products"][0]["sku"] == "ball123"
    finally:
        shiprocket_returns_controller.service = real


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    r = await client.get(URL, params={"per_page": 5})
    print(f"=== GET returns -> {r.status_code}: total {r.json().get('pagination', {}).get('total')}")
    assert r.status_code == 200
    # Creating a return is not run live: it adds a real return order to the account.
    await client.post("/api/v1/shiprocket/auth/logout")


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as client:
        await run_offline_tests(client)
        if "--live" in sys.argv and settings.USEREMAIL:
            await run_live_tests(client)
        else:
            print("\n(Live tests skipped; run with --live)")
    await shiprocket_http.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
