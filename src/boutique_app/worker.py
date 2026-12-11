"""Background loop for boutiques' pickups and shops' stores: asks iThink every ITHINK_RECHECK_SECONDS whether
warehouses waiting for its approval are approved, so a pickup turns READY without anyone pressing a button. One per process,
like the Inventory worker; checking twice is harmless."""
import asyncio
import logging
from typing import Optional
from src.boutique_app.services import BoutiqueService, boutique_service
from src.store_app.services import store_service
from src.config.boutique_config import ITHINK_RECHECK_SECONDS

logger = logging.getLogger(__name__)


class PickupWorker:
    def __init__(self, service: BoutiqueService = boutique_service, interval: float = ITHINK_RECHECK_SECONDS):
        self.service = service
        self.interval = interval
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="pickup-worker")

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
                changed = await self.service.refresh_waiting() + await store_service.work()
                if changed:
                    logger.info("iThink approval check: %s pickup(s) changed", changed)
            except Exception:  # one bad round must not stop the loop
                logger.exception("Pickup approval check failed")


pickup_worker = PickupWorker()
