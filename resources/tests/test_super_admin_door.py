"""ScaleEzy Super Admin's private door (src/core/super_admin_door.py). Offline: a stand-in app, no partner is called.

    python resources/tests/test_super_admin_door.py
"""
import asyncio
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from fastapi import Body, FastAPI, Request
from src.config.security_config import SecurityConfig
from src.core.access_guard import AccessGuard
from src.core.super_admin_door import DOOR_PREFIX, expected

KEY, API = "d" * 40, "k" * 40
OWNER, STAFF = f"root@scaleezy.test; name={quote('Priya రెడ్డి')}; role=super_admin", "ravi@scaleezy.test; name=Ravi; role=access_admin"
passed, failed = 0, []


def check(title, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print(f"  ok   {title}")
    else:
        failed.append(title)
        print(f"  FAIL {title} :: {str(detail)[:300]}")


def stand_in(key=KEY):
    app = FastAPI()

    async def seen(request: Request, body=None):
        person = getattr(request.state, "staff", None)
        return {"path": request.url.path, "query": request.url.query, "person": person, "body": body}

    @app.get("/api/v1/{rest:path}")
    async def read(request: Request, rest: str):
        return await seen(request)

    @app.post("/api/v1/{rest:path}")
    async def write(request: Request, rest: str, body: dict = Body(default={})):
        return await seen(request, body)

    app.add_middleware(AccessGuard, config=SecurityConfig(api_keys=[API], super_admin_key=key, production=True, booking_per_minute=2))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("10.0.0.5", 5000)), base_url="http://test")


async def call(c, method, path, body=None, actor=OWNER, key=KEY, age=0, extra=None, send=None, query=""):
    content = b"" if body is None else json.dumps(body).encode()
    stamp, full = str(int(time.time()) - age), DOOR_PREFIX + path
    headers = {"X-Console-Timestamp": stamp, "X-Console-Actor": actor, "X-Console-Address": "203.0.113.9",
               "X-Console-Signature": expected(key, stamp, method, full, query, actor, "203.0.113.9", content), **(extra or {})}
    r = await c.request(method, full + (f"?{query}" if query else ""), content=send or content, headers={"Content-Type": "application/json", **headers})
    return r.status_code, r.json()


async def main():
    c = stand_in()
    check("a signed call is let in", (await call(c, "GET", "ping")) == (200, {"module": "logistics", "version": 1}))
    status, said = await call(c, "GET", "staff/pickups", query="status=PENDING&q=a%20b")
    check("the route sees its own address and question", (said["path"], said["query"]) == ("/api/v1/staff/pickups", "status=PENDING&q=a%20b"), said)
    check("a super admin is an owner here, by name", (said["person"]["role"], said["person"]["name"]) == ("owner", "Priya రెడ్డి"), said)
    check("anybody else is staff", (await call(c, "GET", "staff/pickups", actor=STAFF))[1]["person"]["role"] == "staff")

    for title, options in (("another key", {"key": "x" * 40}), ("two minutes old", {"age": 120}), ("two minutes ahead", {"age": -120}),
                           ("nobody named", {"actor": "nobody"}), ("somebody else written in", {"extra": {"X-Console-Actor": STAFF}}),
                           ("no signature", {"extra": {"X-Console-Signature": ""}})):
        status, said = await call(c, "GET", "staff/pickups", **options)
        check(f"{title}: refused", (status, said.get("code")) == (401, "bad_signature"), said)
    check("the body changed on the way: refused", (await call(c, "POST", "staff/pickups/1/approve", {"a": 1}, send=b'{"a": 2}'))[0] == 401)
    check("through Cloudflare it does not exist", (await call(c, "GET", "ping", extra={"CF-Ray": "1"}))[0] == 404)
    check("closed without a key", (await call(stand_in(""), "GET", "ping"))[1].get("code") == "service_api_off")
    for path in ("auth/people", "auth/login", "razorpay/webhook", "inventory/events", "inventory/events/"):
        check(f"{path} stays out", (await call(c, "POST", path, {}))[0] == 404)

    status, said = await call(c, "POST", "staff/pickups/1/approve", {"by": "Somebody Else", "note": "ok"}, actor=STAFF)
    check("nobody signs with another name", said["body"] == {"by": "Ravi (ravi@scaleezy.test)", "note": "ok"}, said)
    status, said = await call(c, "POST", "staff/money/wallets/1/recharges", {"amount_paise": 100}, actor=STAFF)
    check("staff cannot change wallet money", status == 403 and "owner" in said["detail"], said)
    check("nor with a doubled slash or capitals the route would not know", (await call(c, "POST", "staff/money/", {}, actor=STAFF))[0] == 403)
    check("staff may look at it", (await call(c, "GET", "staff/money/wallets", actor=STAFF))[0] == 200)
    check("and settle a problem", (await call(c, "POST", "staff/money/issues/4/close", {}, actor=STAFF))[0] == 200)
    check("an owner may", (await call(c, "POST", "staff/money/wallets/1/recharges", {"amount_paise": 100}))[1]["body"]["by"].startswith("Priya"))
    booked = [(await call(c, "POST", "logistics/shipments", {}))[0] for _ in range(3)]
    check("booking keeps its own limit", booked == [200, 200, 429], booked)

    r = await c.get("/api/v1/staff/pickups", headers={"X-Console-Actor": OWNER, "X-Console-Signature": "x"})
    check("the ordinary addresses still need a key", r.status_code == 401)
    check("and a key still works there", (await c.get("/api/v1/staff/pickups", headers={"X-API-Key": API})).status_code == 200)
    check("a too big body is refused", (await call(c, "POST", "staff/pickups/1/approve", {"x": "y" * 1_100_000}))[0] == 413)

    print(f"\n{passed} ok, {len(failed)} failed")
    sys.exit(1 if failed else 0)

asyncio.run(main())
