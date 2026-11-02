"""The ScaleEzy Inventory integration.

Inventory → us:  parcel.ready events (packed and weighed parcels) on POST /inventory/events.
Us → Inventory:  switch a shop on/off, look up products, and report every parcel's booking
                 and status on POST /shops/{clientId}/parcels/{parcel_id}/updates.

Everything here follows Inventory's note of 28 Oct 2026: the courier is booked right after a
parcel is stored (section 3), and Inventory hears BOOKED with the label, every status change and
the cash collected (section 4). A parcel goes READY → BOOKING → BOOKED, or NEEDS_ATTENTION with a
`problem` to fix (e.g. its store not mapped yet, section 5.3); then it can be booked again.
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from src.config.env_config import settings
from src.config.inventory_config import (
    INVENTORY_EVENTS_MAX_SKEW_SECONDS, MAX_PRODUCTS_PER_PAGE, MAX_SKUS_PER_CALL, TRACKING_SYNC_SECONDS, UPDATE_MAX_ATTEMPTS,
    UPDATE_RETRY_BASE_SECONDS, UPDATE_RETRY_MAX_SECONDS, InventoryEndpoints,
)
from src.inventory_app import partners
from src.inventory_app.inventory_client import (
    InventoryAPIError, InventoryHttpClient, InventoryUnavailableError, inventory_http, path_part,
)
from src.inventory_app.parcel_mapper import ParcelProblem, prepare
from src.inventory_app.repository import InventoryRepository, inventory_repository, utcnow
from src.inventory_app.schemas import (
    CashCollectedRequest, InventoryEventBatch, ParcelUpdate, PickupMappingRequest,
)
from src.inventory_app.signature import SignatureError, verify
from src.logistics_app.schemas import Quote
from src.logistics_app.services import LogisticsService, logistics_service

logger = logging.getLogger(__name__)


class NotConfiguredError(Exception):
    """Something needed in .env is missing."""


class ParcelNotFoundError(LookupError):
    pass


class ParcelBusyError(Exception):
    """The parcel is being booked, or already booked."""


class InventoryService:
    def __init__(self, repository: InventoryRepository = inventory_repository, http: InventoryHttpClient = inventory_http,
                 logistics: LogisticsService = logistics_service):
        self.repository = repository
        self.http = http
        self.logistics = logistics
        self._send_lock = asyncio.Lock()

    # ================= Events from Inventory =================

    def check_signature(self, timestamp: Optional[str], body: bytes, signature: Optional[str]) -> None:
        secret = settings.INVENTORY_EVENTS_SECRET.get_secret_value()
        if not secret:
            raise NotConfiguredError("INVENTORY_EVENTS_SECRET is not set, so parcel events cannot be checked")
        verify(secret, timestamp, body, signature, INVENTORY_EVENTS_MAX_SKEW_SECONDS)

    @staticmethod
    def read_batch(body: bytes) -> InventoryEventBatch:
        return InventoryEventBatch.model_validate(json.loads(body))

    async def receive(self, batch: InventoryEventBatch, delivery_id: Optional[str]) -> Dict[str, Any]:
        """Store the batch (each event once). Booking happens after the answer, never inside it."""
        new, repeated, new_parcels = await self.repository.store_events(batch, delivery_id)
        ignored = [e.id for e in batch.events if e.id in new and e.kind != "parcel.ready"]
        if ignored:
            logger.info("Stored %d Inventory event(s) of a kind we do not act on: %s", len(ignored), ignored)
        logger.info("Inventory delivery %s for shop %s: %d new, %d repeated, %d new parcel(s)",
                    delivery_id, batch.clientId, len(new), len(repeated), len(new_parcels))
        return {"accepted": len(new), "duplicates": len(repeated), "parcels": new_parcels}

    async def after_receive(self, parcel_ids: List[str]) -> None:
        """After answering Inventory: book the courier for each new parcel (their note, section 3)."""
        for parcel_id in parcel_ids:
            try:
                await self.book(parcel_id)
            except ParcelBusyError:
                pass  # booked meanwhile by the worker
            except Exception:
                logger.exception("Booking parcel %s failed", parcel_id)

    # ================= Booking =================

    async def book(self, parcel_id: str, again: bool = False) -> Dict[str, Any]:
        """Book one parcel (charged by the partner). `again`: a person retries one that needed attention."""
        from_states = ("READY", "NEEDS_ATTENTION") if again else ("READY",)
        if not await self.repository.claim_for_booking(parcel_id, from_states):
            parcel = await self.repository.get_parcel(parcel_id)
            if parcel is None:
                raise ParcelNotFoundError(f"No parcel {parcel_id}")
            raise ParcelBusyError(f"Parcel {parcel_id} is {parcel['state'].lower().replace('_', ' ')}, not waiting to be booked")

        parcel = await self.repository.get_parcel(parcel_id)
        try:
            await self._book_claimed(parcel)
        except ParcelProblem as problem:
            logger.warning("Parcel %s needs attention: %s", parcel_id, problem.message)
            await self.repository.update_parcel(parcel_id, state="NEEDS_ATTENTION", problem=problem.message)
        except Exception as exc:  # never leave a parcel stuck in BOOKING
            logger.exception("Booking parcel %s failed unexpectedly", parcel_id)
            await self.repository.update_parcel(parcel_id, state="NEEDS_ATTENTION",
                                                problem=f"Booking failed unexpectedly: {partners.describe_error(exc)}")
        await self.send_due_updates(parcel_id)
        return await self.repository.get_parcel(parcel_id)

    async def _book_claimed(self, parcel: Dict[str, Any]) -> None:
        location_id = str((parcel["payload"].get("pickup") or {}).get("location_id") or "")
        pickup = await self.repository.get_pickup(parcel["client_id"], location_id) if location_id else None
        prepared = prepare(parcel["payload"], pickup)

        # Inventory leaves the courier to us (their note, section 0): the cheapest one that can take it.
        quote = await self._cheapest(prepared, pickup)
        provider, courier_id, rate = quote.provider, quote.courier_id, quote.rate
        request = prepared.booking(provider, courier_id)

        try:
            booked = await self.logistics.book(request)
        except Exception as exc:
            raise ParcelProblem(
                f"{provider} did not book the parcel: {partners.describe_error(exc)}. "
                "Check the partner's panel before booking again, so it is not booked twice") from exc

        fields = {k: booked.get(k) for k in ("courier_name", "awb", "provider_order_id", "shipment_id", "tracking_url")}
        fields.update(provider=provider, courier_id=courier_id, rate=rate)
        if not booked.get("booked"):
            await self.repository.update_parcel(parcel["parcel_id"], **fields)
            raise ParcelProblem(f"{provider}: {booked.get('message') or 'no courier was assigned'}")

        extra = await partners.after_booking(provider, booked)
        now = utcnow()
        await self.repository.update_parcel(
            parcel["parcel_id"], state="BOOKED", problem=extra["problem"], label_url=extra["label_url"],
            status="BOOKED", status_at=now, booked_at=now, **fields)
        await self._queue(parcel["parcel_id"], status="BOOKED", at=now)

    async def _cheapest(self, prepared, pickup: Dict[str, Any]) -> Quote:
        usable = {p for p, key in (("shiprocket", "shiprocket_location"), ("ithink", "ithink_warehouse_id")) if pickup.get(key)}
        result = await self.logistics.get_quotes(prepared.quote_query())
        quotes = [q for q in result["quotes"] if q.provider in usable and q.rate is not None
                  and not (prepared.cod and q.cod_available is False)]
        if not quotes:
            answers = "; ".join(f"{r.provider}: {r.status}{f' ({r.message})' if r.message else ''}" for r in result["providers"])
            raise ParcelProblem(
                f"No courier can take this parcel from PIN {prepared.pickup.postcode} to {prepared.customer.pincode}"
                f"{' with cash on delivery' if prepared.cod else ''} through {', '.join(sorted(usable))}. Partners said: {answers}")
        return min(quotes, key=lambda q: q.rate)

    # ================= Updates to Inventory (the outbox) =================

    async def _queue(self, parcel_id: str, *, status: str, at: datetime, cod_collected: Optional[float] = None,
                     note: Optional[str] = None) -> None:
        """Queue an update carrying the parcel's courier, AWB and links as they are now."""
        parcel = await self.repository.get_parcel(parcel_id)
        https = lambda url: url if url and str(url).startswith("https://") else None  # noqa: E731
        update = ParcelUpdate(status=status, courier=parcel.get("courier_name"), awb=parcel.get("awb"),
                              tracking_url=https(parcel.get("tracking_url")), label_url=https(parcel.get("label_url")),
                              at=at, cod_collected=cod_collected, note=note)
        await self.repository.queue_update(parcel_id, parcel["client_id"], update.model_dump(mode="json"))

    async def send_due_updates(self, parcel_id: Optional[str] = None) -> int:
        """Send what is due, oldest first per parcel. Returns how many Inventory accepted."""
        sent = 0
        async with self._send_lock:
            for row in await self.repository.due_updates(utcnow(), parcel_id):
                if await self._send(row):
                    sent += 1
        return sent

    async def _send(self, row: Dict[str, Any]) -> bool:
        path = InventoryEndpoints.PARCEL_UPDATES.format(client_id=path_part(row["client_id"]),
                                                        parcel_id=path_part(row["parcel_id"]))
        attempts = row["attempts"] + 1
        try:
            await self.http.request("POST", path, client_id=row["client_id"], json=row["body"])
        except InventoryAPIError as exc:
            # 400 (refused body) / 404 (unknown parcel, shop switched off) will not change on retry.
            final = exc.status_code in (400, 404, 409, 422) or attempts >= UPDATE_MAX_ATTEMPTS
            await self._retry_or_fail(row, attempts, f"HTTP {exc.status_code}: {exc.message}", final)
            return False
        except Exception as exc:  # unreachable, 5xx, our own setup (keys) — worth retrying
            await self._retry_or_fail(row, attempts, partners.describe_error(exc), attempts >= UPDATE_MAX_ATTEMPTS)
            return False
        await self.repository.mark_update(row["id"], state="SENT", attempts=attempts, sent_at=utcnow(), last_error=None)
        return True

    async def _retry_or_fail(self, row: Dict[str, Any], attempts: int, error: str, final: bool) -> None:
        if final:
            logger.error("Update %s for parcel %s not accepted, giving up: %s", row["id"], row["parcel_id"], error)
            await self.repository.mark_update(row["id"], state="FAILED", attempts=attempts, last_error=error)
            return
        wait = min(UPDATE_RETRY_BASE_SECONDS * 2 ** (attempts - 1), UPDATE_RETRY_MAX_SECONDS)
        logger.warning("Update %s for parcel %s failed (attempt %d), retrying in %ds: %s",
                       row["id"], row["parcel_id"], attempts, wait, error)
        await self.repository.mark_update(row["id"], attempts=attempts, last_error=error,
                                          next_attempt_at=utcnow() + timedelta(seconds=wait))

    async def record_cash(self, parcel_id: str, request: CashCollectedRequest) -> Dict[str, Any]:
        """Cash on delivery has reached us: tell Inventory (`cod_collected`, their note, section 4)."""
        parcel = await self.repository.get_parcel(parcel_id)
        if parcel is None:
            raise ParcelNotFoundError(f"No parcel {parcel_id}")
        if parcel["state"] != "BOOKED" or not parcel.get("status"):
            raise ParcelBusyError(f"Parcel {parcel_id} is not booked, so no cash can have been collected")
        # The update repeats the parcel's current status; Inventory records the cash once per parcel.
        await self._queue(parcel_id, status=parcel["status"], at=parcel.get("status_at") or utcnow(),
                          cod_collected=request.amount)
        await self.send_due_updates(parcel_id)
        return await self.repository.get_parcel(parcel_id)

    # ================= Tracking =================

    async def sync_tracking(self) -> Dict[str, int]:
        """Ask the partners where booked parcels are and tell Inventory about every change (section 4)."""
        now = utcnow()
        todo = await self.repository.parcels_to_track(now - timedelta(seconds=TRACKING_SYNC_SECONDS))

        changed = 0
        by_provider: Dict[str, List[Dict[str, Any]]] = {}
        for parcel in todo:
            by_provider.setdefault(parcel["provider"], []).append(parcel)
        for provider, group in by_provider.items():
            try:
                found = await partners.track(provider, [p["awb"] for p in group])
            except Exception as exc:
                logger.warning("Tracking %d %s parcel(s) failed: %s", len(group), provider, partners.describe_error(exc))
                continue
            for parcel in group:
                if not parcel.get("label_url"):
                    await self._retry_label(parcel)
                scan = found.get(parcel["awb"])
                status = partners.to_inventory_status(scan["text"]) if scan else None
                if status and status != parcel.get("status"):
                    at = partners.partner_time(scan.get("time"), now)
                    await self.repository.update_parcel(parcel["parcel_id"], status=status, status_at=at, tracked_at=now)
                    await self._queue(parcel["parcel_id"], status=status, at=at,
                                      note=scan["text"] if status in ("CANCELLED", "LOST", "FAILED_ATTEMPT") else None)
                    changed += 1
                else:
                    await self.repository.update_parcel(parcel["parcel_id"], tracked_at=now)
        if changed:
            await self.send_due_updates()
        return {"checked": len(todo), "changed": changed}

    async def _retry_label(self, parcel: Dict[str, Any]) -> None:
        """A parcel booked without a label: try again, and send BOOKED once more with it."""
        extra = await partners.after_booking(
            parcel["provider"], {"awb": parcel["awb"], "shipment_id": parcel.get("shipment_id")}, request_pickup=False)
        if extra["problem"]:
            logger.warning("Label for parcel %s still unavailable: %s", parcel["parcel_id"], extra["problem"])
        if extra.get("label_url"):
            await self.repository.update_parcel(parcel["parcel_id"], label_url=extra["label_url"], problem=None)
            await self._queue(parcel["parcel_id"], status="BOOKED", at=parcel["booked_at"] or utcnow())

    # ================= Shops, pickups, products =================

    async def switch_shop(self, client_id: str, on: bool, name: Optional[str] = None) -> Dict[str, Any]:
        await self.http.request("PUT" if on else "DELETE", InventoryEndpoints.SHOP.format(client_id=path_part(client_id)),
                                client_id=client_id)
        return await self.repository.set_shop(client_id, on, name)

    async def list_shops(self) -> List[Dict[str, Any]]:
        return await self.repository.list_shops()

    async def map_pickup(self, client_id: str, location_id: str, request: PickupMappingRequest) -> Dict[str, Any]:
        if not request.shiprocket_location and not request.ithink_warehouse_id:
            raise ValueError("Give a Shiprocket pickup location, an iThink warehouse ID, or both")
        return await self.repository.set_pickup(client_id, location_id, request.model_dump())

    async def list_pickups(self, client_id: str) -> List[Dict[str, Any]]:
        return await self.repository.list_pickups(client_id)

    async def product(self, client_id: str, sku: str, location_id: Optional[str] = None) -> Any:
        path = InventoryEndpoints.PRODUCT.format(client_id=path_part(client_id), sku=path_part(sku))
        return await self.http.request("GET", path, client_id=client_id,
                                       params={"location_id": location_id} if location_id else None)

    async def products(self, client_id: str, skus: List[str], location_id: Optional[str] = None) -> Any:
        params: Dict[str, Any] = {"skus": ",".join(skus[:MAX_SKUS_PER_CALL])}
        if location_id:
            params["location_id"] = location_id
        return await self.http.request("GET", InventoryEndpoints.PRODUCTS.format(client_id=path_part(client_id)),
                                       client_id=client_id, params=params)

    async def list_products(self, client_id: str, cursor: Optional[str] = None, limit: int = MAX_PRODUCTS_PER_PAGE,
                            updated_since: Optional[str] = None, location_id: Optional[str] = None) -> Any:
        """Every active product of the shop, a page at a time: {"products": [...], "next_cursor": ...} (section 2.2a)."""
        params: Dict[str, Any] = {"limit": limit}
        for name, value in (("cursor", cursor), ("updated_since", updated_since), ("location_id", location_id)):
            if value:
                params[name] = value
        return await self.http.request("GET", InventoryEndpoints.PRODUCTS.format(client_id=path_part(client_id)),
                                       client_id=client_id, params=params)

    async def search_products(self, client_id: str, q: str, limit: int) -> Any:
        return await self.http.request("GET", InventoryEndpoints.PRODUCT_SEARCH.format(client_id=path_part(client_id)),
                                       client_id=client_id, params={"q": q, "limit": limit})

    # ================= Reading parcels =================

    async def list_parcels(self, client_id: Optional[str], state: Optional[str], limit: int, offset: int) -> Dict[str, Any]:
        total, rows = await self.repository.list_parcels(client_id, state, limit, offset)
        counts = await self.repository.update_counts([r["parcel_id"] for r in rows])
        return {"total": total, "parcels": [self._view(r, counts, with_payload=False) for r in rows]}

    async def get_parcel(self, parcel_id: str) -> Dict[str, Any]:
        row = await self.repository.get_parcel(parcel_id)
        if row is None:
            raise ParcelNotFoundError(f"No parcel {parcel_id}")
        return self._view(row, await self.repository.update_counts([parcel_id]), with_payload=True)

    @staticmethod
    def _view(row: Dict[str, Any], counts: Dict[str, Dict[str, int]], with_payload: bool) -> Dict[str, Any]:
        mine = counts.get(row["parcel_id"], {})
        view = {k: v for k, v in row.items() if k != "payload"}
        view.update(pending_updates=mine.get("PENDING", 0), failed_updates=mine.get("FAILED", 0))
        if with_payload:
            view["payload"] = row["payload"]
        return view

    # ================= The background worker's round =================

    async def worker_round(self, track: bool) -> None:
        try:
            await self.send_due_updates()
        except Exception:
            logger.exception("Sending updates to Inventory failed")
        try:
            # Parcels stored but not booked yet (e.g. the server restarted right after receiving them).
            await self.after_receive(await self.repository.ready_parcels())
        except Exception:
            logger.exception("Booking waiting parcels failed")
        if track:
            try:
                await self.sync_tracking()
            except Exception:
                logger.exception("Tracking sync failed")


inventory_service = InventoryService()

__all__ = ["InventoryService", "inventory_service", "NotConfiguredError", "ParcelNotFoundError", "ParcelBusyError",
           "SignatureError", "InventoryAPIError", "InventoryUnavailableError"]
