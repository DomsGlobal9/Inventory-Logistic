import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, shiprocket_http
from src.shiprocket_app.shiprocket_auth_app.controller import shiprocket_auth_controller
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class FakeAuthRepository:
    """Stands in for Shiprocket so the offline tests make no network calls."""

    def __init__(self, fail_login: bool = False):
        self.fail_login = fail_login
        self.login_calls = 0
        self.logout_calls = 0

    async def login(self, email, password):
        self.login_calls += 1
        if self.fail_login:
            raise ShiprocketAPIError(403, "Invalid email and password combination")
        return {"token": f"fake-token-{self.login_calls}", "email": email, "company_id": 42}

    async def logout(self, token):
        self.logout_calls += 1
        return {"message": "Successfully logged out"}


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real_service = shiprocket_auth_controller.service
    try:
        # TEST 1: status before login
        repo = FakeAuthRepository()
        service = ShiprocketAuthService(repo)
        shiprocket_auth_controller.service = service
        settings.USEREMAIL, saved_email = "api-user@example.com", settings.USEREMAIL
        saved_password = settings.USERPASSWORD
        settings.USERPASSWORD = type(saved_password)("dummy-password")

        print("=== TEST 1: status with no session ===")
        r = await client.get("/api/v1/shiprocket/auth/status")
        print(f"Status: {r.status_code}, authenticated: {r.json()['authenticated']}")
        assert r.status_code == 200 and r.json()["authenticated"] is False

        # TEST 2: login caches token, never returns it
        print("\n=== TEST 2: login ===")
        r = await client.post("/api/v1/shiprocket/auth/login")
        body = r.json()
        print(f"Status: {r.status_code}, authenticated: {body['authenticated']}, company_id: {body['company_id']}")
        assert r.status_code == 200 and body["authenticated"] is True
        assert "token" not in body and "fake-token" not in r.text
        assert body["company_id"] == "42"

        # TEST 3: get_token reuses the cached token (no second login)
        print("\n=== TEST 3: cached token reused ===")
        t1 = await service.get_token()
        t2 = await service.get_token()
        print(f"Login calls: {repo.login_calls}")
        assert t1 == t2 and repo.login_calls == 1

        # TEST 4: concurrent callers trigger a single login
        print("\n=== TEST 4: concurrent get_token after invalidate ===")
        service.invalidate()
        await asyncio.gather(*(service.get_token() for _ in range(10)))
        print(f"Login calls: {repo.login_calls}")
        assert repo.login_calls == 2

        # TEST 5: logout clears the session
        print("\n=== TEST 5: logout ===")
        r = await client.post("/api/v1/shiprocket/auth/logout")
        print(f"Status: {r.status_code}, body: {r.json()}")
        assert r.status_code == 200 and r.json()["logged_out"] is True
        r = await client.post("/api/v1/shiprocket/auth/logout")
        assert r.json()["logged_out"] is False

        # TEST 6: wrong credentials -> 401
        print("\n=== TEST 6: login rejected by Shiprocket ===")
        shiprocket_auth_controller.service = ShiprocketAuthService(FakeAuthRepository(fail_login=True))
        r = await client.post("/api/v1/shiprocket/auth/login")
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 401

        # TEST 6b: a refused password is not tried again and again (it would get the account locked)
        print("\n=== TEST 6b: refused once -> not asked again by itself; a person, or time, can ===")
        repo = FakeAuthRepository(fail_login=True)
        service = ShiprocketAuthService(repo)
        for _ in range(5):
            try:
                await service.request("GET", "/any")
            except ShiprocketAPIError as exc:
                assert exc.status_code == 403 and "Invalid email" in exc.message
            else:
                raise AssertionError("a refused login must not pass")
        assert repo.login_calls == 1, repo.login_calls
        try:
            await service.login()  # the button on the admin screen
        except ShiprocketAPIError:
            pass
        assert repo.login_calls == 2
        service._refused_until = datetime.now(timezone.utc) - timedelta(seconds=1)  # the wait is over
        repo.fail_login = False
        assert await service.get_token() and repo.login_calls == 3
        service.invalidate()
        assert await service.get_token() and repo.login_calls == 4  # and it works as before
        print("OK")

        # TEST 7: missing credentials -> 500 with a clear message
        print("\n=== TEST 7: credentials missing ===")
        settings.USEREMAIL = ""
        shiprocket_auth_controller.service = ShiprocketAuthService(FakeAuthRepository())
        r = await client.post("/api/v1/shiprocket/auth/login")
        print(f"Status: {r.status_code}, detail: {r.json()['detail']}")
        assert r.status_code == 500 and "USEREMAIL" in r.json()["detail"]
    finally:
        settings.USEREMAIL = saved_email
        settings.USERPASSWORD = saved_password
        shiprocket_auth_controller.service = real_service


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, free endpoints only) #####")
    if not settings.USEREMAIL or not settings.USERPASSWORD.get_secret_value():
        print("Skipped: USEREMAIL / USERPASSWORD not set in .env")
        return

    print("=== LIVE 1: login ===")
    r = await client.post("/api/v1/shiprocket/auth/login")
    body = r.json()
    print(f"Status: {r.status_code}, authenticated: {body.get('authenticated')}, expires_at: {body.get('expires_at')}")
    if r.status_code != 200:
        print(f"Detail: {body.get('detail')}")
    assert r.status_code == 200 and body["authenticated"] is True

    print("\n=== LIVE 2: status ===")
    r = await client.get("/api/v1/shiprocket/auth/status")
    print(f"Status: {r.status_code}, authenticated: {r.json()['authenticated']}")
    assert r.json()["authenticated"] is True

    print("\n=== LIVE 3: logout ===")
    r = await client.post("/api/v1/shiprocket/auth/logout")
    print(f"Status: {r.status_code}, body: {r.json()}")
    assert r.status_code == 200 and r.json()["logged_out"] is True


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
