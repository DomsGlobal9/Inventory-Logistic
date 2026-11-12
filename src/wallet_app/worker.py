"""Background loop: asks Razorpay every RECHARGE_SYNC_SECONDS about recharges still waiting, so a
payment is credited even when the browser closed before Checkout reported back and no webhook is
set up. Crediting is once only, so checking twice (or alongside the webhook) is harmless."""
import asyncio
import logging
from typing import Optional
from src.config.wallet_config import RECHARGE_SYNC_SECONDS
from src.wallet_app.services import WalletService, wallet_service

logger = logging.getLogger(__name__)


class RechargeWorker:
    def __init__(self, service: WalletService = wallet_service, interval: float = RECHARGE_SYNC_SECONDS):
        self.service = service
        self.interval = interval
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="recharge-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            try:
                credited = await self.service.sync_waiting()
                if credited:
                    logger.info("Recharge check: %s recharge(s) credited", credited)
            except Exception:  # one bad round must not stop the loop
                logger.exception("Recharge check failed")


recharge_worker = RechargeWorker()
