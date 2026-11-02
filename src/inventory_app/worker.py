"""One background loop per server process: resend updates Inventory has not accepted yet,
book parcels that were stored but not booked yet, and ask the partners where booked
parcels are every TRACKING_SYNC_SECONDS.

Run the API with a single worker process (uvicorn's default). Several processes would each run
this loop; that is safe for booking (a parcel is claimed atomically) but sends some updates twice,
which Inventory ignores.
"""
import asyncio
import logging
import time
from typing import Optional
from src.config.inventory_config import TRACKING_SYNC_SECONDS, WORKER_INTERVAL_SECONDS
from src.inventory_app.services import InventoryService, inventory_service

logger = logging.getLogger(__name__)


class InventoryWorker:
    def __init__(self, service: InventoryService = inventory_service):
        self.service = service
        self._task: Optional[asyncio.Task] = None
        self._last_tracking = 0.0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="inventory-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        logger.info("Inventory worker started (every %ss, tracking every %ss)", WORKER_INTERVAL_SECONDS, TRACKING_SYNC_SECONDS)
        while True:
            now = time.monotonic()
            track = now - self._last_tracking >= TRACKING_SYNC_SECONDS
            if track:
                self._last_tracking = now
            try:
                await self.service.worker_round(track)
            except Exception:  # one bad round must not stop the loop
                logger.exception("Inventory worker round failed")
            await asyncio.sleep(WORKER_INTERVAL_SECONDS)


inventory_worker = InventoryWorker()
