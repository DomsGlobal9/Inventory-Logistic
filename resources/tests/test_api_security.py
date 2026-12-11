"""API key check and rate limits (src/core/access_guard.py). Offline: a stand-in app, no partner is called.

python resources/tests/test_api_security.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.config.security_config import API_KEY_HEADER, SecurityConfig, _usable_keys
from src.core.access_guard import AccessGuard, key_id
from src.core.rate_limit import RateLimiter

KEY = "k" * 40
OTHER_KEY = "o" * 40
ORIGIN = "http://127.0.0.1:5173"


def stand_in(config: SecurityConfig) -> FastAPI:
    """Routes shaped like the real ones; handlers only say they were reached."""
    app = FastAPI()

    @app.get("/")
    async def health():
        return {"status": "ok"}

    @app.get("/api/v1/logistics/quotes")
    async def quotes():
        return {"reached": "quotes"}

    @app.post("/api/v1/logistics/shipments")
    async def book():
        return {"reached": "book"}

    @app.post("/api/v1/inventory/events")
    async def events():
        return {"reached": "events"}

    @app.post("/api/v1/staff/money/wallets/1/recharges")
    async def add_money():
        return {"reached": "money"}

    app.add_middleware(AccessGuard, config=config)
    app.add_middleware(CORSMiddleware, allow_origins=[ORIGIN], allow_methods=["*"],
                       allow_headers=["Content-Type", "Authorization", API_KEY_HEADER])
    return app


def client(config: SecurityConfig, ip: str = "203.0.113.7") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=stand_in(config), client=(ip, 5000))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def keyed(**kw) -> SecurityConfig:
    return SecurityConfig(**{"api_keys": [KEY, OTHER_KEY], **kw})


async def run_tests():
    print("=== TEST 1: no keys in development -> open and unlimited, as before ===")
    async with client(SecurityConfig(rate_per_minute=1, booking_per_minute=1)) as c:
        assert (await c.get("/api/v1/logistics/quotes")).json() == {"reached": "quotes"}
        for _ in range(3):
            assert (await c.post("/api/v1/logistics/shipments")).status_code == 200
        assert (await c.get("/")).status_code == 200
    print("OK")

    print("\n=== TEST 2: keys set -> missing or wrong key refused, right key let through ===")
    async with client(keyed()) as c:
        r = await c.get("/api/v1/logistics/quotes")
        assert r.status_code == 401 and API_KEY_HEADER in r.json()["detail"]
        assert r.headers["www-authenticate"].startswith("ApiKey")
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: "x" * 40})).status_code == 401
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: KEY})).status_code == 200
        assert (await c.get("/api/v1/logistics/quotes", headers={"Authorization": f"Bearer {KEY}"})).status_code == 200
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: OTHER_KEY})).status_code == 200
        assert (await c.post("/api/v1/logistics/shipments")).status_code == 401
        assert (await c.get("/")).status_code == 200, "the health check stays open"
    print("OK: 401 without / with a wrong key; X-API-Key, Bearer and a second (rotation) key work")

    print("\n=== TEST 3: production with no key configured -> every call refused, not open ===")
    async with client(SecurityConfig(production=True)) as c:
        r = await c.get("/api/v1/logistics/quotes")
        assert r.status_code == 503 and "LOGISTICS_API_KEYS" in r.json()["detail"]
        assert (await c.get("/")).status_code == 200
    print("OK")

    print("\n=== TEST 4: Inventory's signed events skip the key (their own signature) but are limited ===")
    async with client(keyed(events_per_minute=2)) as c:
        assert (await c.post("/api/v1/inventory/events")).json() == {"reached": "events"}
        assert (await c.post("/api/v1/inventory/events")).status_code == 200
        r = await c.post("/api/v1/inventory/events")
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    print("OK")

    print("\n=== TEST 5: general limit per key; another key has its own allowance ===")
    async with client(keyed(rate_per_minute=3)) as c:
        for _ in range(3):
            assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: KEY})).status_code == 200
        r = await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: KEY})
        assert r.status_code == 429 and "Too many requests" in r.json()["detail"]
        assert 1 <= int(r.headers["retry-after"]) <= 20
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: OTHER_KEY})).status_code == 200
    print("OK: 4th call in a minute -> 429 with Retry-After; the other key unaffected")

    print("\n=== TEST 6: charged calls (booking) have a much lower limit ===")
    async with client(keyed(booking_per_minute=2)) as c:
        h = {API_KEY_HEADER: KEY}
        assert (await c.post("/api/v1/logistics/shipments", headers=h)).status_code == 200
        assert (await c.post("/api/v1/logistics/shipments", headers=h)).status_code == 200
        r = await c.post("/api/v1/logistics/shipments", headers=h)
        assert r.status_code == 429 and "booking" in r.json()["detail"]
        assert (await c.get("/api/v1/logistics/quotes", headers=h)).status_code == 200, "quotes still work"
    print("OK")

    print("\n=== TEST 7: wrong keys are limited per address, so a key cannot be guessed ===")
    async with client(keyed(auth_failures_per_minute=3)) as c:
        for _ in range(3):
            assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: "guess" * 8})).status_code == 401
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: "guess" * 8})).status_code == 429
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: KEY})).status_code == 200, \
            "the real key still works from the same address"
    print("OK")

    print("\n=== TEST 8: a caller cannot dodge the limit with a made-up X-Forwarded-For ===")
    async with client(keyed(auth_failures_per_minute=2)) as c:
        for fake in ("1.1.1.1", "2.2.2.2", "3.3.3.3"):
            r = await c.get("/api/v1/logistics/quotes",
                            headers={"X-Forwarded-For": f"{fake}, 198.51.100.9", API_KEY_HEADER: "nope" * 10})
        assert r.status_code == 429, "the proxy-added (last) address is what counts"
    print("OK")

    print("\n=== TEST 9: CORS preflight passes, and refusals still carry CORS headers ===")
    async with client(keyed()) as c:
        r = await c.options("/api/v1/logistics/quotes", headers={
            "Origin": ORIGIN, "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": API_KEY_HEADER})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == ORIGIN
        r = await c.get("/api/v1/logistics/quotes", headers={"Origin": ORIGIN})
        assert r.status_code == 401 and r.headers["access-control-allow-origin"] == ORIGIN
        r = await c.get("/api/v1/logistics/quotes", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in r.headers
    print("OK")

    print("\n=== TEST 10: short keys are ignored; keys are never logged, only a short hash ===")
    assert _usable_keys(f"short, {KEY} ,,{OTHER_KEY}") == [KEY, OTHER_KEY]
    assert KEY not in key_id(KEY) and key_id(KEY) == key_id(KEY) != key_id(OTHER_KEY)
    print("OK")

    print("\n=== TEST 11: wallet money needs a money key; an ordinary key cannot add money ===")
    money, path = "m" * 40, "/api/v1/staff/money/wallets/1/recharges"
    async with client(keyed(money_keys=[money])) as c:  # a boutique's wallet from the admin screen: the same rule
        for other in ("/api/v1/staff/wallets", "/api/v1/staff/wallets/7/adjustments", "/api/v1/staff/wallets/7/enabled"):
            assert (await c.post(other, headers={API_KEY_HEADER: KEY})).status_code == 403, other
            assert (await c.post(other, headers={API_KEY_HEADER: money})).status_code != 403, other
    async with client(keyed(money_keys=[money])) as c:
        assert (await c.post(path)).status_code == 401
        r = await c.post(path, headers={API_KEY_HEADER: KEY})
        assert r.status_code == 403 and "LOGISTICS_MONEY_KEYS" in r.json()["detail"]
        assert (await c.post(path, headers={API_KEY_HEADER: money})).status_code == 200
        assert (await c.get("/api/v1/logistics/quotes", headers={API_KEY_HEADER: money})).status_code == 200
    async with client(keyed(production=True)) as c:  # forgotten on the server: refused, not open
        assert (await c.post(path, headers={API_KEY_HEADER: KEY})).status_code == 403
    print("OK")

    print("\n=== TEST 12: the limiter refills over time ===")
    now = [0.0]
    limiter = RateLimiter(2, window_seconds=60, clock=lambda: now[0])
    assert limiter.hit("a") == 0 and limiter.hit("a") == 0
    wait = limiter.hit("a")
    assert 29 <= wait <= 31, wait
    now[0] = 31
    assert limiter.hit("a") == 0
    print("OK")

    print("\n=== TEST 13: the real app documents the key and is wrapped by the guard ===")
    from src.main import app
    spec = app.openapi()
    assert spec["components"]["securitySchemes"]["ApiKey"]["name"] == API_KEY_HEADER
    assert spec["paths"]["/api/v1/logistics/shipments"]["post"]["security"] == [{"ApiKey": []}]
    assert "security" not in spec["paths"]["/api/v1/inventory/events"]["post"]
    assert any(m.cls is AccessGuard for m in app.user_middleware)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.head("/")).status_code == 200 and (await c.get("/")).json()["status"] == "ok"
    print("OK")

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
