"""Signing in to the Logistics admin page (src/staff_app, src/core/access_guard.py). Offline: nothing leaves this computer.

    python resources/tests/test_staff_login.py

WALLET_TEST_DATABASE_URL=postgresql://... runs it on a throwaway Postgres database (its tables are dropped).
"""
import asyncio
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from src.config.env_config import settings
from src.config.security_config import SecurityConfig, security_config
from src.core import access_guard, db
from src.core.access_guard import AccessGuard
from src.inventory_app.repository import utcnow
from src.main_router import main_router
from src.staff_app.models import staff_sessions, staff_users
from src.staff_app.services import TRIES, TRIES_ANYWHERE, staff_service

KEY, MONEY = "k" * 40, "m" * 40
FIRST, FIRST_PASSWORD, OWN = "owner@example.com", "first-password-1", "my own long password"
TESTS = []


def case(title):
    def add(fn):
        TESTS.append((title, fn))
        return fn
    return add


class Page:
    """The admin page in one browser: an address, and the sign-in it holds."""

    def __init__(self, ip="203.0.113.7", config=None):
        config = config or SecurityConfig(api_keys=[KEY], money_keys=[MONEY], production=True, rate_per_minute=100000, auth_failures_per_minute=1000)
        app = FastAPI()
        app.include_router(main_router)
        app.add_middleware(AccessGuard, config=config)
        self.app, self.token = app, None
        self.at(ip)

    def at(self, ip):
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=(ip, 5000)), base_url="http://test", timeout=60)
        return self

    async def ask(self, method, path, body=None, expect=(200, 201), headers=None):
        headers = headers if headers is not None else ({"Authorization": f"Bearer {self.token}"} if self.token else {})
        r = await self.c.request(method, "/api/v1" + path, json=body, headers=headers)
        ok = expect if isinstance(expect, tuple) else (expect,)
        assert r.status_code in ok, (method, path, r.status_code, r.text[:300])
        return r.json()

    async def sign_in(self, email, password, expect=200):
        self.token = None
        answer = await self.ask("POST", "/auth/login", {"email": email, "password": password}, expect)
        if expect == 200:
            self.token = answer["token"]
        return answer


async def owner_page():
    """The first owner, with a password of their own."""
    page = Page()
    await page.sign_in(FIRST, FIRST_PASSWORD)
    await page.ask("POST", "/auth/password", {"current": FIRST_PASSWORD, "new": OWN})
    return page


async def person(owner, email, role="staff"):
    """Someone an owner added, who has chosen a password. Returns their page."""
    made = await owner.ask("POST", "/auth/people", {"email": email, "name": email.split("@")[0].title(), "role": role})
    page = Page()
    await page.sign_in(email, made["temporary_password"])
    await page.ask("POST", "/auth/password", {"current": made["temporary_password"], "new": OWN})
    page.id = made["person"]["id"]
    return page


# ================= Signing in =================

@case("without a sign-in nothing opens; the page can only ask whether one is needed")
async def _():
    page = Page()
    for path in ("/staff/wallets", "/inventory/shops", "/shiprocket/account/wallet", "/auth/me", "/auth/people"):
        await page.ask("GET", path, expect=401)
        for made_up in ("scz_", "scz_nothing", "scz_" + "x" * 43, "nonsense", ""):
            await page.ask("GET", path, expect=401, headers={"Authorization": f"Bearer {made_up}"})
    security_config.api_keys = [KEY]
    try:
        assert await page.ask("GET", "/auth/state") == {"sign_in_required": True, "ready": True}
    finally:
        security_config.api_keys = []
    assert (await page.ask("GET", "/auth/state"))["sign_in_required"] is False  # a development server without keys


@case("the first owner signs in, must choose a password before anything opens, and then everything does")
async def _():
    page = Page()
    answer = await page.sign_in("  Owner@Example.com ", FIRST_PASSWORD)
    assert answer["person"]["role"] == "owner" and answer["person"]["must_change_password"] and "password_hash" not in str(answer)
    assert "password first" in (await page.ask("GET", "/staff/wallets", expect=403))["detail"]
    await page.ask("GET", "/auth/me")
    for wrong, code in (("short", 422), (FIRST_PASSWORD, 400), (FIRST, 400)):
        await page.ask("POST", "/auth/password", {"current": FIRST_PASSWORD, "new": wrong}, expect=code)
    await page.ask("POST", "/auth/password", {"current": "not my password", "new": OWN}, expect=400)
    assert not (await page.ask("POST", "/auth/password", {"current": FIRST_PASSWORD, "new": OWN}))["must_change_password"]
    await page.ask("GET", "/staff/wallets")
    await Page().sign_in(FIRST, FIRST_PASSWORD, expect=401)
    await Page().sign_in(FIRST, OWN)


@case("a wrong password and an unknown email get the same answer")
async def _():
    a = await Page().sign_in(FIRST, "wrong", expect=401)
    b = await Page().sign_in("nobody@example.com", "wrong", expect=401)
    assert a == b == {"detail": "The email or the password is not right."}


@case("five wrong tries and that address waits, also with the right password; the real person elsewhere does not")
async def _():
    thief = Page("198.51.100.9")
    for _ in range(TRIES):
        await thief.sign_in(FIRST, "guess", expect=401)
    assert "Too many wrong tries" in (await thief.sign_in(FIRST, FIRST_PASSWORD, expect=429))["detail"]
    await Page("203.0.113.50").sign_in(FIRST, FIRST_PASSWORD)
    await thief.sign_in("someone-else@example.com", "guess", expect=401)  # another email is counted by itself


@case("many wrong tries from many addresses at once: no more than the limit are looked at")
async def _():
    await owner_page()
    codes = []

    async def guess(n):
        r = await Page(f"198.51.100.{n}").c.post("/api/v1/auth/login", json={"email": FIRST, "password": "guess"})
        codes.append(r.status_code)
    await asyncio.gather(*(guess(n) for n in range(TRIES_ANYWHERE + 12)))
    looked_at = codes.count(401)  # one more is allowed every 18 seconds, and a slow computer takes that long
    assert TRIES_ANYWHERE <= looked_at <= TRIES_ANYWHERE + 3 and looked_at + codes.count(429) == len(codes), codes


@case("getting it right forgets the wrong tries")
async def _():
    page = Page()
    for _ in range(4):
        for _ in range(TRIES - 1):
            await page.sign_in(FIRST, "oops", expect=401)
        await page.sign_in(FIRST, FIRST_PASSWORD)


@case("one address cannot hammer the sign-in")
async def _():
    page, codes = Page(), []
    for n in range(40):
        codes.append((await page.c.post("/api/v1/auth/login", json={"email": f"p{n}@example.com", "password": ""})).status_code)
    assert codes[:30] == [422] * 30 and 429 in codes[30:]


@case("signing out, twelve hours, and a made-up or old sign-in: all ended")
async def _():
    page = await owner_page()
    old = page.token
    assert await page.ask("POST", "/auth/logout") == {"ok": True}
    assert "sign in again" in (await page.ask("GET", "/auth/me", expect=401))["detail"]
    await page.sign_in(FIRST, OWN)
    assert page.token != old
    async with db.get_engine().begin() as conn:
        await conn.execute(update(staff_sessions).values(expires_at=utcnow() - timedelta(seconds=1)))
    await page.ask("GET", "/auth/me", expect=401)


@case("a new password signs me out everywhere else, and keeps this browser")
async def _():
    here = await owner_page()
    there = Page()
    await there.sign_in(FIRST, OWN)
    await here.ask("POST", "/auth/password", {"current": OWN, "new": "another long password"})
    await here.ask("GET", "/auth/me")
    await there.ask("GET", "/auth/me", expect=401)


@case("what we keep opens nothing: no password and no sign-in can be read from the database")
async def _():
    page = await owner_page()
    async with db.get_engine().connect() as conn:
        kept = str([tuple(r) for t in (staff_users, staff_sessions) for r in await conn.execute(select(t))])
    assert page.token not in kept and OWN not in kept and FIRST_PASSWORD not in kept and "scrypt$16384$8$1$" in kept


@case("the database is away: the sign-in is not believed, and the words are plain")
async def _():
    page, real = await owner_page(), access_guard.staff_service.who

    async def away(token):
        raise OSError("connection refused at 10.0.0.1")
    access_guard.staff_service.who = away
    try:
        answer = await page.ask("GET", "/staff/wallets", expect=503)
    finally:
        access_guard.staff_service.who = real
    assert "10.0.0.1" not in str(answer) and "Try again in a minute" in answer["detail"]


# ================= Owners and staff =================

@case("staff see wallets and do the daily work, but cannot change money or people; an owner can")
async def _():
    owner = await owner_page()
    staff = await person(owner, "ravi@example.com")
    for path in ("/staff/wallets", "/staff/money/wallets", "/staff/money/issues", "/inventory/shops"):
        await staff.ask("GET", path)
    for method, path, body in (("PUT", "/staff/wallets/7/enabled", {"enabled": True, "by": "x"}), ("PUT", "/staff/money/settings", {"margin_paise": 0, "by": "x"}),
                               ("POST", "/staff/wallets/7/adjustments", {"amount": 100, "reason": "gift", "by": "x"}),
                               ("POST", "/staff/money/wallets/1/recharges", {"amount_paise": 100, "utr": "UTR123456", "by": "x"}),
                               ("PATCH", "/staff/money/wallets/1", {"by": "x", "enforced": False}), ("POST", "/staff/money/nightly", None)):
        assert "Only an owner" in (await staff.ask(method, path, body, expect=403))["detail"], path
    await staff.ask("PUT", "/inventory/shops/shop-9/pickups/84ab", {"name": "Main Store", "postcode": "500001", "shiprocket_location": "Primary"})
    for method, path, body in (("GET", "/auth/people", None), ("POST", "/auth/people", {"email": "a@b.co", "name": "A", "role": "owner"}),
                               ("PATCH", f"/auth/people/{staff.id}", {"role": "owner"}), ("POST", "/auth/people/1/reset-password", None)):
        await staff.ask(method, path, body, expect=403)
    await owner.ask("PUT", "/staff/money/settings", {"margin_paise": 1200, "by": "x"})


@case("staff may say a problem is settled: that moves no money, and it is written with their name")
async def _():
    owner = await owner_page()
    staff = await person(owner, "ravi@example.com")
    from src.wallet_app import issues
    await issues.open_issue("bill-differs", "bill-differs:x:1", "A bill differs")
    issue = (await staff.ask("GET", "/staff/money/issues"))[0]
    done = await staff.ask("POST", f"/staff/money/issues/{issue['id']}/close", {"note": "Asked them", "by": "x"})
    assert done["state"] == "CLOSED" and done["closed_by"] == "Ravi (ravi@example.com)", done
    for path in ("/staff/money/issues/1/close/../../settings", "/staff/money/issues/x/close"):
        await staff.ask("POST", path, {"by": "x"}, expect=(403, 404))


@case("a quick person is not stopped: one screen asks for many things at once")
async def _():
    page = Page(config=SecurityConfig(api_keys=[KEY], money_keys=[MONEY], production=True, rate_per_minute=5))
    await page.sign_in(FIRST, FIRST_PASSWORD)
    for _ in range(60):
        await page.ask("GET", "/auth/me")


@case("who did it is who is signed in, whatever the page says")
async def _():
    owner = await owner_page()
    wallet = await owner.ask("PUT", "/staff/money/wallets/by-owner", {"kind": "shop", "owner_id": "shop-1"})
    path = f"/staff/money/wallets/{wallet['wallet_id']}"
    await owner.ask("POST", f"{path}/corrections", {"amount_paise": 500, "reason": "A test", "by": "Somebody Else", "request_id": "request-1"})
    await owner.ask("POST", f"{path}/corrections", {"amount_paise": 500, "reason": "No name given", "request_id": "request-2"})
    lines = (await owner.ask("GET", f"{path}/entries"))["entries"]
    assert {line["by"] for line in lines} == {"owner (owner@example.com)"} and len(lines) == 2, lines
    # A server with its own key still says who pressed the button there.
    await owner.ask("POST", f"{path}/corrections", {"amount_paise": 500, "reason": "From the Console", "by": "Asha", "request_id": "request-3"},
                    headers={"X-API-Key": MONEY})
    assert (await owner.ask("GET", f"{path}/entries"))["entries"][0]["by"] == "Asha"


@case("keys work as before, and a key is not a person: it cannot touch the accounts")
async def _():
    page = Page()
    await page.ask("GET", "/inventory/shops", headers={"X-API-Key": KEY})
    await page.ask("GET", "/staff/wallets", headers={"X-API-Key": MONEY})
    await page.ask("GET", "/staff/wallets", headers={"X-API-Key": KEY}, expect=403)
    for key in (KEY, MONEY):
        for method, path in (("GET", "/auth/people"), ("GET", "/auth/me"), ("POST", "/auth/people/1/reset-password")):
            await page.ask(method, path, headers={"X-API-Key": key}, expect=401)


@case("an owner adds a person: the temporary password is shown once, works once, and the same email cannot be added twice")
async def _():
    owner = await owner_page()
    made = await owner.ask("POST", "/auth/people", {"email": " Meena@Example.com", "name": " Meena ", "role": "staff"})
    assert made["person"]["email"] == "meena@example.com" and made["person"]["name"] == "Meena" and made["person"]["created_by"] == "owner (owner@example.com)"
    assert made["temporary_password"] not in str(await owner.ask("GET", "/auth/people"))
    await owner.ask("POST", "/auth/people", {"email": "MEENA@example.com", "name": "Meena"}, expect=409)
    for wrong in ({"email": "not an email", "name": "A"}, {"email": "a@b.co", "name": " "}, {"email": "a@b.co", "name": "A", "role": "god"}, {}):
        await owner.ask("POST", "/auth/people", wrong, expect=422)
    page = Page()
    await page.sign_in("meena@example.com", made["temporary_password"])
    await page.ask("POST", "/auth/password", {"current": made["temporary_password"], "new": OWN})
    await Page().sign_in("meena@example.com", made["temporary_password"], expect=401)


@case("switching a person off ends their sign-in at once; on again, they sign in as before")
async def _():
    owner = await owner_page()
    staff = await person(owner, "ravi@example.com")
    await owner.ask("PATCH", f"/auth/people/{staff.id}", {"active": False})
    await staff.ask("GET", "/inventory/shops", expect=401)
    await staff.sign_in("ravi@example.com", OWN, expect=401)
    await owner.ask("PATCH", f"/auth/people/{staff.id}", {"active": True})
    await staff.sign_in("ravi@example.com", OWN)


@case("a role changes at once, in the browser that is already open")
async def _():
    owner = await owner_page()
    staff = await person(owner, "ravi@example.com")
    await staff.ask("PUT", "/staff/money/settings", {"margin_paise": 0}, expect=403)
    await owner.ask("PATCH", f"/auth/people/{staff.id}", {"role": "owner"})
    await staff.ask("PUT", "/staff/money/settings", {"margin_paise": 0})
    await owner.ask("PATCH", f"/auth/people/{staff.id}", {"role": "staff"})
    await staff.ask("PUT", "/staff/money/settings", {"margin_paise": 0}, expect=403)


@case("a forgotten password: an owner gives a new one, the old one and every open browser stop working")
async def _():
    owner = await owner_page()
    staff = await person(owner, "ravi@example.com")
    new = (await owner.ask("POST", f"/auth/people/{staff.id}/reset-password"))["temporary_password"]
    await staff.ask("GET", "/auth/me", expect=401)
    await staff.sign_in("ravi@example.com", OWN, expect=401)
    assert (await staff.sign_in("ravi@example.com", new))["person"]["must_change_password"]
    await owner.ask("POST", "/auth/people/999/reset-password", expect=404)


@case("there is always an owner: not the last one, not yourself, also when two owners remove each other at the same moment")
async def _():
    owner = await owner_page()
    me = (await owner.ask("GET", "/auth/me"))["id"]
    for change in ({"active": False}, {"role": "staff"}):
        await owner.ask("PATCH", f"/auth/people/{me}", change, expect=409)
    await owner.ask("POST", f"/auth/people/{me}/reset-password", expect=409)
    other = await person(owner, "asha@example.com", "owner")
    codes = [r.status_code for r in await asyncio.gather(
        owner.c.patch(f"/api/v1/auth/people/{other.id}", json={"active": False}, headers={"Authorization": f"Bearer {owner.token}"}),
        other.c.patch(f"/api/v1/auth/people/{me}", json={"active": False}, headers={"Authorization": f"Bearer {other.token}"}))]
    async with db.get_engine().connect() as conn:
        left = [r.id for r in await conn.execute(select(staff_users.c.id).where(staff_users.c.role == "owner", staff_users.c.active.is_(True)))]
    assert len(left) == 1 and 200 in codes, (codes, left)


# ================= The first account =================

@case("starting the server again changes nothing: the owner keeps the password they chose")
async def _():
    await owner_page()
    for _ in range(2):
        await staff_service.first_owner()
    await Page().sign_in(FIRST, OWN)
    await Page().sign_in(FIRST, FIRST_PASSWORD, expect=401)


@case("the only owner forgot the password: a new one on the server lets them in again, also after being switched off")
async def _():
    page = await owner_page()
    async with db.get_engine().begin() as conn:
        await conn.execute(update(staff_users).values(active=False, role="staff"))
    settings.STAFF_FIRST_PASSWORD = SecretStr("a brand new password")
    await staff_service.first_owner()
    await page.ask("GET", "/auth/me", expect=401)
    answer = await page.sign_in(FIRST, "a brand new password")
    assert answer["person"]["role"] == "owner" and answer["person"]["must_change_password"]


@case("no first account, a weak password or a wrong email on the server: no account is made, and the server starts")
async def _():
    async with db.get_engine().begin() as conn:
        await conn.execute(staff_users.delete())
    for email, password in (("", ""), ("owner@example.com", "short"), ("owner", "a long enough password"), ("", "a long enough password")):
        settings.STAFF_FIRST_EMAIL, settings.STAFF_FIRST_PASSWORD = email, SecretStr(password)
        await staff_service.first_owner()
    assert (await Page().ask("GET", "/auth/state"))["ready"] is False
    settings.STAFF_FIRST_EMAIL, settings.STAFF_FIRST_PASSWORD = FIRST, SecretStr(FIRST_PASSWORD)
    await asyncio.gather(*(staff_service.first_owner() for _ in range(4)))  # several copies of the server starting
    assert len(await staff_service.people()) == 1


async def main() -> None:
    url = os.environ.get("WALLET_TEST_DATABASE_URL")
    engine = db.build_engine(url) if url else create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    db.use_engine(engine)
    print(f"Database: {engine.url.render_as_string(hide_password=True)}\n")
    saved, failed = (settings.STAFF_FIRST_EMAIL, settings.STAFF_FIRST_PASSWORD), []
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        for title, test in TESTS:
            if only not in title:
                continue
            await db.create_tables()
            async with engine.begin() as conn:
                await conn.run_sync(db.metadata.drop_all)
            await db.create_tables()
            staff_service.tries.reset()
            staff_service.tries_anywhere.reset()
            settings.STAFF_FIRST_EMAIL, settings.STAFF_FIRST_PASSWORD = FIRST, SecretStr(FIRST_PASSWORD)
            await staff_service.first_owner()
            try:
                await test()
                print(f"OK    {title}")
            except Exception as exc:
                failed.append(title)
                import traceback
                where = [f for f in traceback.extract_tb(exc.__traceback__) if "test_staff_login" in f.filename][-1]
                print(f"FAIL  {title}\n      line {where.lineno}: {where.line}\n      {exc.__class__.__name__}: {str(exc)[:500]}")
    finally:
        settings.STAFF_FIRST_EMAIL, settings.STAFF_FIRST_PASSWORD = saved
        await db.close_engine()
    if failed:
        print(f"\n{len(failed)} of {len(TESTS)} FAILED")
        sys.exit(1)
    print(f"\n>>> ALL {len(TESTS)} TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main())
