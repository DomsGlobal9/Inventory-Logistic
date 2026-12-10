import asyncio
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.logistics_app.controller import logistics_controller
from src.logistics_app.schemas import Quote
from src.logistics_app.services import LogisticsService

URL = "/api/v1/logistics/quotes"
PARAMS = {"pickup_postcode": "500001", "delivery_postcode": "560038", "weight": 0.5}


class FakeProvider:
    def __init__(self, code, delay=0.0, rates=(), error=None):
        self.code, self.delay, self.rates, self.error = code, delay, rates, error

    async def quote(self, query):
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return [Quote(provider=self.code, courier_id=f"{self.code}-{i}", courier_name=f"{self.code} courier {i}",
                      rate=rate, estimated_delivery_days=days) for i, (rate, days) in enumerate(self.rates)]


def use(providers, timeout=0.8):
    logistics_controller.service = LogisticsService({p.code: p for p in providers}, timeout=timeout)


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake providers) #####")
    real = logistics_controller.service
    try:
        print("=== TEST 1: two providers merged, cheapest first, asked in PARALLEL ===")
        use([FakeProvider("a", 0.5, [(120.0, 4), (90.0, 6)]), FakeProvider("b", 0.5, [(100.0, 2)])])
        t = time.perf_counter()
        r = await client.get(URL, params=PARAMS)
        ms = (time.perf_counter() - t) * 1000
        body = r.json()
        print(f"Status: {r.status_code}, took {ms:.0f} ms (two 500 ms providers), rates: {[q['rate'] for q in body['quotes']]}")
        assert r.status_code == 200 and [q["rate"] for q in body["quotes"]] == [90.0, 100.0, 120.0]
        assert body["cheapest"]["rate"] == 90.0 and body["fastest"]["provider"] == "b"
        assert ms < 990, "providers must run in parallel (~500 ms), not one after another (1000 ms or more)"

        print("\n=== TEST 2: slow provider hits the time limit, the other is still returned ===")
        use([FakeProvider("fast", 0.05, [(100.0, 3)]), FakeProvider("slow", 5, [(50.0, 3)])], timeout=0.3)
        t = time.perf_counter()
        r = await client.get(URL, params=PARAMS)
        ms = (time.perf_counter() - t) * 1000
        body = r.json()
        print(f"Status: {r.status_code}, took {ms:.0f} ms, providers: {[(p['provider'], p['status']) for p in body['providers']]}")
        assert r.status_code == 200 and ms < 600 and body["total_quotes"] == 1
        assert {p["provider"]: p["status"] for p in body["providers"]} == {"fast": "ok", "slow": "timeout"}

        print("\n=== TEST 3: failing provider -> 'error', others still returned ===")
        use([FakeProvider("ok", 0, [(100.0, 3)]), FakeProvider("broken", 0, error=RuntimeError("Shiprocket returned HTTP 502"))])
        body = (await client.get(URL, params=PARAMS)).json()
        print(f"providers: {body['providers']}")
        assert body["total_quotes"] == 1 and body["providers"][1]["status"] == "error"
        assert "502" in body["providers"][1]["message"]

        print("\n=== TEST 4: no provider can deliver -> serviceable false ===")
        use([FakeProvider("a", 0, [])])
        body = (await client.get(URL, params=PARAMS)).json()
        print(f"serviceable: {body['serviceable']}, quotes: {body['total_quotes']}")
        assert body["serviceable"] is False and body["cheapest"] is None

        print("\n=== TEST 5: bad input -> 422 ===")
        r = await client.get(URL, params={**PARAMS, "pickup_postcode": "5001"})
        r2 = await client.get(URL, params={"pickup_postcode": "500001", "delivery_postcode": "560038"})
        print(f"Bad PIN -> {r.status_code}, missing weight -> {r2.status_code}")
        assert r.status_code == 422 and r2.status_code == 422
    finally:
        logistics_controller.service = real

    await run_ithink_connector_tests()


class FakeIThinkHttp:
    """Answers like the real iThink /rate/check.json (shape captured from production)."""

    def __init__(self, error=None):
        self.error, self.sent = error, None

    async def post(self, path, data):
        self.sent = data
        if self.error:
            raise self.error
        def row(name, service, rate, tat, pickup="Y", cod="Y"):
            return {"logistic_name": name, "service_type": service, "prepaid": "Y", "cod": cod, "pickup": pickup,
                    "freight_charges": rate - 20, "cod_charges": 0, "gst_charges": 10, "rate": rate, "delivery_tat": str(tat)}

        return {"status": "success", "status_code": 200, "zone": "B", "expected_delivery_date": "2 to 5 Days",
                "edd_date": {"min_edd": "2026-10-31", "max_edd": "2026-11-03"},
                "data": [row("Xpressbees", "Surface", 87.46, 3), row("Delhivery", "Air", 120.0, 2),
                         row("Shadowfax", "Surface", 66.6, 5, pickup="N"), row("Maruti", "Surface", 55.21, 5, cod="N")]}


async def run_ithink_connector_tests():
    from src.ithink_app.ithink_client import IThinkAPIError
    from src.logistics_app.providers.ithink_provider import IThinkProvider
    from src.logistics_app.schemas import QuoteQuery

    print("\n=== TEST 6: iThink connector maps rows and filters pickup / payment ===")
    http = FakeIThinkHttp()
    quotes = await IThinkProvider(http).quote(QuoteQuery(pickup_postcode="500001", delivery_postcode="560038", weight=0.5, declared_value=1499))
    print(f"Prepaid -> {[(q.courier_name, q.rate, q.estimated_delivery_days) for q in quotes]}")
    print(f"Sent: { {k: v for k, v in http.sent.items()} }")
    assert [q.courier_id for q in quotes] == ["xpressbees:surface", "delhivery:air", "maruti:surface"]  # Shadowfax: no pickup
    assert quotes[0].provider == "ithink" and quotes[0].etd == "2026-11-03" and quotes[0].freight_charge == 67.46
    assert http.sent == {"from_pincode": "500001", "to_pincode": "560038", "shipping_weight_kg": "0.5",
                         "order_type": "forward", "payment_method": "prepaid", "product_mrp": "1499"}

    cod = await IThinkProvider(FakeIThinkHttp()).quote(QuoteQuery(pickup_postcode="500001", delivery_postcode="560038", weight=0.5, cod=True))
    air = await IThinkProvider(FakeIThinkHttp()).quote(QuoteQuery(pickup_postcode="500001", delivery_postcode="560038", weight=0.5, mode="Air"))
    print(f"COD -> {[q.courier_id for q in cod]} (Maruti has no COD); Air only -> {[q.courier_id for q in air]}")
    assert "maruti:surface" not in [q.courier_id for q in cod] and [q.courier_id for q in air] == ["delhivery:air"]

    print("\n=== TEST 7: iThink 'not serviceable' -> no couriers; other errors -> raised; MRP fallback ===")
    http = FakeIThinkHttp(error=IThinkAPIError(400, "The Pincode 999999 is not serviceable."))
    none = await IThinkProvider(http).quote(QuoteQuery(pickup_postcode="500001", delivery_postcode="999999", weight=0.5))
    print(f"Unserviceable -> {none}, product_mrp sent without declared_value: {http.sent['product_mrp']}")
    assert none == [] and http.sent["product_mrp"] == "1"
    try:
        await IThinkProvider(FakeIThinkHttp(error=IThinkAPIError(401, "Invalid access token"))).quote(
            QuoteQuery(pickup_postcode="500001", delivery_postcode="560038", weight=0.5))
        raise AssertionError("expected IThinkAPIError")
    except IThinkAPIError as exc:
        print(f"Auth error is raised (reported as provider 'error'): {exc}")


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TEST (real Shiprocket + iThink, read-only) #####")
    live = {**PARAMS, "declared_value": 1499}
    t = time.perf_counter()
    await client.get(URL, params=live)  # first call logs in to Shiprocket and opens both connections
    print(f"(first call, cold: {(time.perf_counter() - t) * 1000:.0f} ms)")
    for cod in ("false", "true"):
        t = time.perf_counter()
        r = await client.get(URL, params={**live, "cod": cod})
        ms = (time.perf_counter() - t) * 1000
        body = r.json()
        print(f"=== cod={cod} -> {r.status_code} in {ms:.0f} ms | providers: {[(p['provider'], p['status'], p['quotes'], p['duration_ms']) for p in body['providers']]}")
        for q in body["quotes"][:8]:
            print(f"    {q['provider']:<10} {q['courier_name']:<32} Rs {q['rate']:<8} {q['estimated_delivery_days']} days")
        print(f"    cheapest: {body['cheapest']['provider']} {body['cheapest']['courier_name']} · fastest: {body['fastest']['provider']} {body['fastest']['courier_name']}")
        assert r.status_code == 200 and {p["provider"]: p["status"] for p in body["providers"]} == {"shiprocket": "ok", "ithink": "ok"}
        assert {q["provider"] for q in body["quotes"]} == {"shiprocket", "ithink"}
        assert [q["rate"] for q in body["quotes"]] == sorted(q["rate"] for q in body["quotes"])
    await client.post("/api/v1/shiprocket/auth/logout")


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as client:
        await run_offline_tests(client)
        if "--live" in sys.argv and settings.USEREMAIL:
            await run_live_tests(client)
        else:
            print("\n(Live test skipped; run with --live)")
    await shiprocket_http.close()
    from src.ithink_app.ithink_client import ithink_http
    await ithink_http.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
