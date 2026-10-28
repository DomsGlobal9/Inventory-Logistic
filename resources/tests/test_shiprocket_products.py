import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_products_app.controller import shiprocket_products_controller
from src.shiprocket_app.shiprocket_products_app.services import ShiprocketProductsService

URL = "/api/v1/shiprocket"

PRODUCT = {"id": 338016635, "sku": "EMBROIDERED-DUPATTA", "hsn": "", "name": "Embroidered Dupatta", "category_name": "Default Category",
           "weight": "0.5 Kg", "mrp": "649.00", "cost_price": "0.00", "quantity": 3, "dimensions": "10 x 10 x 10 cm", "status": "ACTIVE"}
INVENTORY = {"id": 473229557, "sku": "COTTON-KURTI-INDIGO", "name": "Cotton Kurti - Indigo", "total_quantity": 6,
             "available_quantity": 4, "blocked_quantity": 2, "updated_on": "28 Oct 2026 04:23 PM"}
META = {"pagination": {"total": 7, "count": 1, "per_page": 1, "current_page": 1, "total_pages": 7}}


class FakeRepository:
    def __init__(self):
        self.params = []

    async def list_products(self, params):
        self.params.append(params)
        return {"data": [PRODUCT], "meta": META}

    async def get_product(self, product_id):
        if product_id != 338016635:
            raise ShiprocketAPIError(400, "This product is either inactive or does not exist")
        return {"data": PRODUCT}

    async def list_inventory(self, params):
        self.params.append(params)
        return {"data": [INVENTORY], "meta": META}


def use_fake() -> FakeRepository:
    repo = FakeRepository()
    shiprocket_products_controller.service = ShiprocketProductsService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real = shiprocket_products_controller.service
    try:
        print("=== TEST 1: list products ===")
        repo = use_fake()
        r = await client.get(f"{URL}/products", params={"per_page": 1, "sort_by": "sku", "sort": "ASC"})
        body = r.json()
        print(f"Status: {r.status_code}, sent: {repo.params[0]}, first: {body['products'][0]['name']} mrp={body['products'][0]['mrp']}")
        assert r.status_code == 200 and repo.params[0] == {"page": 1, "per_page": 1, "sort": "ASC", "sort_by": "sku"}
        assert body["products"][0]["mrp"] == 649.0 and body["products"][0]["hsn"] is None and body["pagination"]["total_pages"] == 7

        print("\n=== TEST 2: product details + unknown product (400) -> 404 ===")
        r = await client.get(f"{URL}/products/338016635")
        r2 = await client.get(f"{URL}/products/1")
        print(f"Known -> {r.status_code} {r.json()['sku']}; unknown -> {r2.status_code}: {r2.json()['detail']}")
        assert r.status_code == 200 and r2.status_code == 404

        print("\n=== TEST 3: inventory ===")
        r = await client.get(f"{URL}/inventory")
        item = r.json()["inventory"][0]
        print(f"Status: {r.status_code}, {item['sku']}: total {item['total_quantity']}, available {item['available_quantity']}, blocked {item['blocked_quantity']}")
        assert r.status_code == 200 and item["available_quantity"] == 4 and item["blocked_quantity"] == 2

        r = await client.get(f"{URL}/products", params={"sort_by": "price"})
        assert r.status_code == 422
    finally:
        shiprocket_products_controller.service = real


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    r = await client.get(f"{URL}/products", params={"per_page": 5})
    body = r.json()
    print(f"=== GET products -> {r.status_code}: total {body['pagination']['total']}, e.g. {[p['name'] for p in body['products'][:3]]}")
    assert r.status_code == 200
    if body["products"]:
        d = await client.get(f"{URL}/products/{body['products'][0]['id']}")
        print(f"=== GET product {body['products'][0]['id']} -> {d.status_code}: {d.json().get('sku')}")
        assert d.status_code == 200
    r = await client.get(f"{URL}/inventory", params={"per_page": 5})
    print(f"=== GET inventory -> {r.status_code}: {[(i['sku'], i['available_quantity']) for i in r.json()['inventory'][:3]]}")
    assert r.status_code == 200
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
