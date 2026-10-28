import asyncio
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from src.main import app
from src.config.env_config import settings
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.shiprocket_app.shiprocket_account_app.controller import shiprocket_account_controller
from src.shiprocket_app.shiprocket_account_app.services import ShiprocketAccountService

URL = "/api/v1/shiprocket/account"


class FakeRepository:
    def __init__(self, wallet=None, statement=None, discrepancy=None):
        self.wallet = wallet or {"data": {"balance_amount": "-291539.83"}}
        self.statement = statement or {"data": [
            {"transaction_id": "", "description": "Wallet Balance", "balance_amount": "200", "debit_amount": "", "credit_amount": ""},
            {"transaction_id": "T1", "order_id": "16161616", "awb_code": "AWB1", "description": "Freight", "debit_amount": "113.40", "balance_amount": "86.60", "created_at": "28 Oct 2026"},
        ]}
        self.discrepancy = discrepancy or {"status": 200, "data": [], "upper_fold_text": "The entered weight ..."}
        self.params = None

    async def get_wallet_balance(self):
        return self.wallet

    async def get_statement(self, params):
        self.params = params
        return self.statement

    async def get_discrepancies(self):
        return self.discrepancy


def use_fake(**kwargs) -> FakeRepository:
    repo = FakeRepository(**kwargs)
    shiprocket_account_controller.service = ShiprocketAccountService(repo)
    return repo


async def run_offline_tests(client: httpx.AsyncClient):
    print("##### OFFLINE TESTS (fake Shiprocket) #####")
    real = shiprocket_account_controller.service
    try:
        print("=== TEST 1: wallet balance (text -> number, negative allowed) ===")
        use_fake()
        r = await client.get(f"{URL}/wallet")
        print(f"Status: {r.status_code}, body: {r.json()}")
        assert r.status_code == 200 and r.json() == {"balance": -291539.83, "currency": "INR"}

        print("\n=== TEST 2: statement (date params, empty strings -> null, pagination fallback) ===")
        repo = use_fake()
        r = await client.get(f"{URL}/statement", params={"from_date": "2026-10-01", "to_date": "2026-10-28", "per_page": 5})
        body = r.json()
        print(f"Status: {r.status_code}, sent: {repo.params}, entries: {len(body['entries'])}, pagination: {body['pagination']}")
        assert r.status_code == 200 and repo.params == {"page": 1, "per_page": 5, "from": "2026-10-01", "to": "2026-10-28"}
        assert body["entries"][0]["debit_amount"] is None and body["entries"][0]["balance_amount"] == 200.0
        assert body["entries"][1]["debit_amount"] == 113.4 and body["pagination"]["total"] == 2

        print("\n=== TEST 3: discrepancies (none / some) ===")
        use_fake()
        r = await client.get(f"{URL}/discrepancies")
        print(f"None -> {r.json()}")
        assert r.json() == {"total": 0, "discrepancies": [], "message": "No weight discrepancies"}
        use_fake(discrepancy={"data": [{"awb_code": "AWB1", "charged_weight": "1.5"}], "upper_fold_text": "The entered weight was incorrect."})
        r = await client.get(f"{URL}/discrepancies")
        print(f"Some -> {r.json()}")
        assert r.json()["total"] == 1 and r.json()["message"] == "The entered weight was incorrect."

        print("\n=== TEST 4: unexpected wallet response -> 502 ===")
        use_fake(wallet={"data": {}})
        r = await client.get(f"{URL}/wallet")
        print(f"Status: {r.status_code}")
        assert r.status_code == 502
    finally:
        shiprocket_account_controller.service = real


async def run_live_tests(client: httpx.AsyncClient):
    print("\n##### LIVE TESTS (real Shiprocket, read-only) #####")
    for path in ("wallet", "statement?per_page=5", "discrepancies"):
        r = await client.get(f"{URL}/{path}")
        print(f"=== GET {path} -> {r.status_code}: {str(r.json())[:220]}")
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
