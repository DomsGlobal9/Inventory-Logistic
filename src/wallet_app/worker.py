"""Background loop for money: asks Razorpay about recharges still waiting (a closed browser, no webhook),
reads our partner balances every 15 minutes, settles boutiques' unclear bookings, and runs the nightly check. One per process; every step is safe to run twice."""
import asyncio
import logging
import time
from typing import Optional
from src.boutique_app.shipments import shipment_service
from src.config.wallet_config import BALANCE_READ_SECONDS
from src.wallet_app import nightly
from src.wallet_app.balances import partner_accounts
from src.wallet_app.online import online_recharges

logger = logging.getLogger(__name__)

ROUND_SECONDS = 5 * 60


class MoneyWorker:
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._last_read = float("-inf")

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="money-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def round(self) -> None:
        steps = [("Checking online recharges", online_recharges.sync_waiting),
                 ("Settling boutiques' bookings", shipment_service.settle_unclear), ("The nightly check", nightly.run_if_due)]
        if time.monotonic() - self._last_read >= BALANCE_READ_SECONDS:
            self._last_read = time.monotonic()
            steps.insert(0, ("Reading our partner balances", partner_accounts.read_all))
        for name, step in steps:
            try:
                await step()
            except Exception:  # one step failing must not stop the others
                logger.exception("%s failed", name)

    async def _run(self) -> None:
        while True:
            await self.round()
            await asyncio.sleep(ROUND_SECONDS)


money_worker = MoneyWorker()
