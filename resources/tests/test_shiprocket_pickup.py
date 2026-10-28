import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService
from src.shiprocket_app.shiprocket_pickup_app.controller import shiprocket_pickup_controller
from src.shiprocket_app.shiprocket_pickup_app.services import ShiprocketPickupService

SAMPLE_LIST = {
    "data": {
        "shipping_address": [
            {
                "id": 4984500, "pickup_location": "Casa Moderna", "address": "1900 GF, Sector 45",
                "address_2": "near Park 1", "city": "Gurgaon", "state": "Haryana", "country": "India",
                "pin_code": "122003", "email": "abcxyz@gmail.com", "phone": "9667667496", "name": "CASA MODERNA",
                "status": 2, "phone_verified": 1, "lat": "28.44", "long": "77.07", "is_primary_location": 1,
            }
        ],
        "allow_more": "true",
        "company_name": "CASA MODERNA",
    }
}

SAMPLE_ADD = {
    "success": True,
    "address": {
        "pickup_code": "Boutique Main Store", "address": "Shop 12, MG Road", "address_2": "", "city": "Bengaluru",
        "state": "Karnataka", "country": "India", "pin_code": "560001", "phone": "9876543210",
        "email": "store@example.com", "name": "Priya Sharma", "status": 1, "phone_verified": 0, "id": 1856901,
    },
    "pickup_id": 1856901,
    "company_name": "ShiprocketTest",
}

VALID_BODY = {
    "pickup_location": "Boutique Main Store", "name": "Priya Sharma", "email": "store@example.com",
    "phone": "9876543210", "address": "Shop 12, MG Road", "city": "Bengaluru", "state": "Karnataka",
    "pin_code": "560001",
}


class FakeHttp:
    """Fake Shiprocket HTTP client: records calls; can reject the first token with 401."""

    def __init__(self, reject_first_token: bool = False, add_error: ShiprocketAPIError = None):
        self.reject_first_token = reject_first_token
        self.add_error = add_error
        self.calls = []

    async def request(self, method, path, *, token=None, json=None, **kwargs):
        self.calls.append((method, path, token, json))
        if self.reject_first_token and token == "token-1":
            raise ShiprocketAPIError(401, "Token has expired")
        if path.endswith("/addpickup"):
            if self.add_error:
                raise self.add_error
            return SAMPLE_ADD
        return SAMPLE_LIST


class FakeAuthRepository:
    def __init__(self, http):
        self.http = http
        self.logins = 0

    async def login(self, email, password):
        self.logins += 1
        return {"token": f"token-{self.logins}", "email": email, "company_id": 1}

    async def logout(self, token):
        return {"message": "ok"}


def use_fake(http):
    """Point the pickup controller at a pickup service backed by a fake Shiprocket."""
    from src.shiprocket_app.shiprocket_pickup_app.repository import ShiprocketPickupRepository

    auth_repo = FakeAuthRepository(http)
    auth = ShiprocketAuthService(auth_repo)
    shiprocket_pickup_controller.service = ShiprocketPickupService(ShiprocketPickupRepository(auth))
    return auth_repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real_service = shiprocket_pickup_controller.service
    saved_email, saved_password = settings.USEREMAIL, settings.USERPASSWORD
    settings.USEREMAIL = "api-user@example.com"
    settings.USERPASSWORD = type(saved_password)("dummy-password")
    try:
        print("=== TEST 1: list pickup locations ===")
        http = FakeHttp()
        use_fake(http)
        r = await client.get("/api/v1/shiprocket/pickup-locations")
        body = r.json()
        print(f"Status: {r.status_code}, total: {body['total']}, first: {body['pickup_locations'][0]['pickup_location']}")
        assert r.status_code == 200 and body["total"] == 1
        loc = body["pickup_locations"][0]
        assert loc["id"] == 4984500 and loc["phone_verified"] is True and loc["is_primary_location"] is True
        assert body["allow_more"] is True and http.calls[0][2] == "token-1"

        print("\n=== TEST 2: add pickup location ===")
        http = FakeHttp()
        use_fake(http)
        r = await client.post("/api/v1/shiprocket/pickup-locations", json=VALID_BODY)
        body = r.json()
        print(f"Status: {r.status_code}, pickup_id: {body['pickup_id']}, name: {body['pickup_location']['pickup_location']}")
        assert r.status_code == 201 and body["pickup_id"] == 1856901
        assert body["pickup_location"]["pickup_location"] == "Boutique Main Store"
        assert body["pickup_location"]["phone_verified"] is False
        sent = http.calls[0][3]
        assert sent["country"] == "India" and "address_2" not in sent

        print("\n=== TEST 3: invalid body rejected before calling Shiprocket ===")
        http = FakeHttp()
        use_fake(http)
        bad = {**VALID_BODY, "phone": "12345", "pin_code": "56001"}
        r = await client.post("/api/v1/shiprocket/pickup-locations", json=bad)
        print(f"Status: {r.status_code}, fields: {[e['loc'][-1] for e in r.json()['detail']]}")
        assert r.status_code == 422 and http.calls == []

        print("\n=== TEST 4: Shiprocket validation error passed through ===")
        error = ShiprocketAPIError(422, "Not a valid mobile number", {"errors": {"phone": ["The phone field is required."]}})
        use_fake(FakeHttp(add_error=error))
        r = await client.post("/api/v1/shiprocket/pickup-locations", json=VALID_BODY)
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 422 and r.json()["detail"]["errors"]["phone"]

        print("\n=== TEST 5: expired token -> automatic re-login and retry ===")
        http = FakeHttp(reject_first_token=True)
        auth_repo = use_fake(http)
        r = await client.get("/api/v1/shiprocket/pickup-locations")
        print(f"Status: {r.status_code}, logins: {auth_repo.logins}, tokens used: {[c[2] for c in http.calls]}")
        assert r.status_code == 200 and auth_repo.logins == 2
        assert [c[2] for c in http.calls] == ["token-1", "token-2"]
    finally:
        settings.USEREMAIL, settings.USERPASSWORD = saved_email, saved_password
        shiprocket_pickup_controller.service = real_service


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    if not settings.USEREMAIL or not settings.USERPASSWORD.get_secret_value():
        print("Skipped: USEREMAIL / USERPASSWORD not set in .env")
        return

    print("=== LIVE 1: list pickup locations ===")
    r = await client.get("/api/v1/shiprocket/pickup-locations")
    body = r.json()
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        print(f"Total: {body['total']}, allow_more: {body['allow_more']}")
        for loc in body["pickup_locations"]:
            print(f"  - {loc['pickup_location']} | {loc['city']}, {loc['state']} {loc['pin_code']} | phone_verified: {loc['phone_verified']}")
    else:
        print(f"Detail: {body.get('detail')}")
    assert r.status_code == 200

    # Adding a location is not run live: it creates a permanent address in the Shiprocket account.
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
