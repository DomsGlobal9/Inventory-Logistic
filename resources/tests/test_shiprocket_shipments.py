import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.shiprocket_app.shiprocket_shipments_app.controller import shiprocket_shipments_controller
from src.shiprocket_app.shiprocket_shipments_app.services import ShiprocketShipmentsService

URL = "/api/v1/shiprocket/shipments"

LIST = {
    "data": [{"id": 1359534392, "order_id": 1363269133, "awb": "", "status": "CANCELED", "payment_method": "cod",
              "created_at": "25th May 2026 06:28 PM", "products": [{"name": "Purple banaras dora silk", "sku": "zheQ", "quantity": 1}]}],
    # Real Shiprocket: total as text (= page size), count/total_pages null, only links.next says there is more
    "meta": {"pagination": {"total": "20", "count": None, "total_pages": None, "per_page": "20", "current_page": 1,
                            "links": {"previous": None, "next": "http://apiv2.shiprocket.in/v1/external/shipments?page=2"}}},
}
DETAIL = {"data": {
    "id": 16016920, "order_id": 16167171, "courier": None, "awb": None, "method": "Standard", "weight": "0.800",
    "dimensions": "30.00x25.00x5.00", "quantity": 1, "cost": "0.00", "cod_charges": "0.00", "total": "9000.00", "status": 8,
    "shipping_address": {"city": "New Delhi", "state": "DELHI", "address": "House 221B", "country": "India", "pincode": "110002"},
    "created_at": {"date": "2019-07-31 12:37:41.000000", "timezone_type": 3, "timezone": "Asia/Kolkata"},
}}


class FakeRepository:
    def __init__(self):
        self.params = None

    async def list_shipments(self, params):
        self.params = params
        return LIST

    async def get_shipment(self, shipment_id):
        return DETAIL if shipment_id == 16016920 else None  # unknown IDs: empty body


def use_fake() -> FakeRepository:
    repo = FakeRepository()
    shiprocket_shipments_controller.service = ShiprocketShipmentsService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real = shiprocket_shipments_controller.service
    try:
        print("=== TEST 1: list shipments (pagination with text / null values) ===")
        repo = use_fake()
        r = await client.get(URL, params={"sort": "DESC"})
        body = r.json()
        print(f"Status: {r.status_code}, sent: {repo.params}, pagination: {body['pagination']}")
        assert r.status_code == 200 and repo.params == {"page": 1, "per_page": 20, "sort": "DESC"}
        assert body["pagination"] == {"total": 20, "count": 1, "per_page": 20, "current_page": 1, "total_pages": 2,
                                      "has_next": True, "total_known": False}
        assert body["shipments"][0]["awb"] is None and body["shipments"][0]["products"][0]["quantity"] == 1

        print("\n=== TEST 2: shipment details (status code -> name, nested date) ===")
        r = await client.get(f"{URL}/16016920")
        body = r.json()
        print(f"Status: {r.status_code}, status: {body['status_code']} = {body['status']}, created: {body['created_at']}, city: {body['shipping_address']['city']}")
        assert r.status_code == 200 and body["status"] == "Cancelled" and body["created_at"] == "2019-07-31 12:37:41"
        assert body["weight"] == 0.8 and body["total"] == 9000.0

        print("\n=== TEST 3: unknown shipment (empty body) -> 404 ===")
        r = await client.get(f"{URL}/1")
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 404
    finally:
        shiprocket_shipments_controller.service = real


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    r = await client.get(URL, params={"per_page": 5})
    body = r.json()
    print(f"=== GET shipments -> {r.status_code}: total {body['pagination']['total']}, pages {body['pagination']['total_pages']}")
    assert r.status_code == 200
    if body["shipments"]:
        sid = body["shipments"][0]["id"]
        d = await client.get(f"{URL}/{sid}")
        print(f"=== GET shipment {sid} -> {d.status_code}: {d.json().get('status')} · {d.json().get('dimensions')}")
        assert d.status_code == 200
    r = await client.get(f"{URL}/1")
    print(f"=== GET shipment 1 -> {r.status_code}")
    assert r.status_code == 404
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
