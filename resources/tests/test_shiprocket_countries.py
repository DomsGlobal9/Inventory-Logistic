import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_countries_app.controller import shiprocket_countries_controller
from src.shiprocket_app.shiprocket_countries_app.services import ShiprocketCountriesService

URL = "/api/v1/shiprocket"


class FakeRepository:
    async def list_countries(self):
        return {"status": 200, "data": [
            {"id": 99, "name": "India", "iso_code_2": "IN", "iso_code_3": "IND", "isd_code": "+91", "postcode_required": 1},
            {"id": 1, "name": "Afghanistan", "iso_code_2": "AF", "iso_code_3": "AFG", "isd_code": "+93", "postcode_required": 0},
        ], "eu_countries": []}

    async def list_zones(self, country_id):
        if country_id != 99:
            return {"status": 200, "data": [{"name": "None"}]}  # Shiprocket's answer for unknown countries
        return {"status": 200, "data": [{"id": 1475, "country_id": 99, "code": "AN", "state_code": "35", "name": "Andaman and Nicobar Islands"}]}

    async def get_postcode(self, postcode):
        if postcode == "560038":
            return {"success": True, "postcode_details": {"postcode": "560038", "city": "Bangalore", "locality": ["Indiranagar (Bangalore)"],
                                                          "state": "Karnataka", "state_code": "KA", "country": "India", "latitude": "12.97", "longitude": "77.64"}}
        if postcode == "000000":  # real Shiprocket: "success" with placeholder data
            return {"success": True, "postcode_details": {"postcode": "000000", "city": "Maharashtra", "locality": ["Maharashtra"], "state": "India", "state_code": "", "country": ""}}
        raise ShiprocketAPIError(403, f"Mapped City-State details not found for {postcode}")


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real = shiprocket_countries_controller.service
    shiprocket_countries_controller.service = ShiprocketCountriesService(FakeRepository())
    try:
        print("=== TEST 1: countries ===")
        r = await client.get(f"{URL}/countries")
        body = r.json()
        print(f"Status: {r.status_code}, total: {body['total']}, first: {body['countries'][0]}")
        assert r.status_code == 200 and body["total"] == 2 and body["countries"][0]["postcode_required"] is True

        print("\n=== TEST 2: zones (India / unknown country) ===")
        r = await client.get(f"{URL}/countries/99/zones")
        r2 = await client.get(f"{URL}/countries/12345/zones")
        print(f"India -> {r.status_code} {r.json()['zones'][0]['name']}; unknown -> {r2.status_code}")
        assert r.status_code == 200 and r.json()["total"] == 1 and r2.status_code == 404

        print("\n=== TEST 3: postcode (valid / placeholder 'success' / 403 / bad format) ===")
        r = await client.get(f"{URL}/postcodes/560038")
        print(f"560038 -> {r.status_code}: {r.json()}")
        assert r.status_code == 200 and r.json()["localities"] == ["Indiranagar (Bangalore)"] and r.json()["state_code"] == "KA"
        codes = [(await client.get(f"{URL}/postcodes/{p}")).status_code for p in ("000000", "999999", "12ab56")]
        print(f"000000 / 999999 / 12ab56 -> {codes}")
        assert codes == [404, 404, 422]
    finally:
        shiprocket_countries_controller.service = real


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    r = await client.get(f"{URL}/countries")
    india = next((c for c in r.json()["countries"] if c["iso_code_2"] == "IN"), None)
    print(f"=== GET countries -> {r.status_code}: {r.json()['total']} countries, India = {india}")
    assert r.status_code == 200 and india
    r = await client.get(f"{URL}/countries/{india['id']}/zones")
    print(f"=== GET India zones -> {r.status_code}: {r.json()['total']} zones")
    assert r.status_code == 200
    for pin, expected in (("560038", 200), ("000000", 404)):
        r = await client.get(f"{URL}/postcodes/{pin}")
        print(f"=== GET postcode {pin} -> {r.status_code}: {str(r.json())[:140]}")
        assert r.status_code == expected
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
