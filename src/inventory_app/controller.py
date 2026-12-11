import json
import logging
from datetime import datetime
from typing import Any, Awaitable, Dict, List, Optional
from fastapi import BackgroundTasks, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from src.inventory_app.inventory_client import (
    InventoryAPIError, InventoryConfigError, InventoryUnavailableError,
)
from src.inventory_app.schemas import CashCollectedRequest, PickupMappingRequest
from src.inventory_app.services import (
    InventoryService, NotConfiguredError, ParcelBusyError, ParcelNotFoundError, inventory_service,
)
from src.inventory_app.signature import SignatureError
from src.wallet_app.rules import WalletError

logger = logging.getLogger(__name__)


def refusal(code: int, message: str) -> JSONResponse:
    """Inventory's own envelope, for answers Inventory reads."""
    return JSONResponse(status_code=code, content={"success": False, "message": message})


def to_http_exception(exc: Exception) -> HTTPException:
    """Map Inventory / parcel errors to the HTTP error our API returns."""
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, WalletError):
        return HTTPException(status_code=exc.status, detail={"message": exc.message, **exc.data} if exc.data else exc.message)
    if isinstance(exc, ParcelNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ParcelBusyError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, (InventoryConfigError, NotConfiguredError)):
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    if isinstance(exc, InventoryUnavailableError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message)
    if isinstance(exc, InventoryAPIError):
        if exc.status_code in (401, 403):
            # Our token was refused: our key / issuer is not (yet) trusted by Inventory, a server-side problem.
            return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Inventory refused our service token: {exc.message}")
        if exc.status_code in (400, 404, 409, 422):
            detail: Dict[str, Any] = {"message": exc.message}
            if isinstance(exc.payload, dict) and exc.payload.get("sku"):
                detail["sku"] = exc.payload["sku"]
            return HTTPException(status_code=exc.status_code, detail=detail)
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Inventory error: {exc.message}")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, (OSError, DBAPIError)):
        # The database is unreachable or refused us (wrong DATABASE_URL, server down): a setup problem.
        logger.error("Database not reachable (%s: %s). Check DATABASE_URL in .env", exc.__class__.__name__, exc)
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                             detail="Our database is not reachable. Check DATABASE_URL in .env and restart.")
    logger.exception("Unexpected error in the Inventory integration")
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Unexpected error: {exc}")


async def call(task: Awaitable[Any]) -> Any:
    try:
        return await task
    except Exception as exc:
        raise to_http_exception(exc)


class InventoryController:
    def __init__(self, service: InventoryService = inventory_service):
        self.service = service

    async def receive_events(self, request: Request, background: BackgroundTasks):
        """Inventory's parcel events. Answer fast; booking happens afterwards."""
        body = await request.body()
        try:
            self.service.check_signature(request.headers.get("x-inventory-timestamp"), body,
                                         request.headers.get("x-inventory-signature"))
        except NotConfiguredError as exc:
            logger.error("Refusing Inventory events: %s", exc)
            return refusal(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))  # Inventory retries later
        except SignatureError as exc:
            logger.warning("Refusing Inventory events: %s", exc)
            return refusal(status.HTTP_401_UNAUTHORIZED, str(exc))
        try:
            batch = self.service.read_batch(body)
        except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
            logger.error("Unreadable Inventory delivery %s: %s", request.headers.get("x-inventory-delivery-id"), exc)
            return refusal(status.HTTP_400_BAD_REQUEST, "The body is not an Inventory event batch")
        try:
            result = await self.service.receive(batch, request.headers.get("x-inventory-delivery-id"))
        except Exception:
            logger.exception("Could not store Inventory delivery")
            return refusal(status.HTTP_503_SERVICE_UNAVAILABLE, "Could not store the events; please retry")
        if result["parcels"]:
            background.add_task(self.service.after_receive, result["parcels"])
        return {"success": True, "data": result}

    async def list_shops(self) -> List[Dict[str, Any]]:
        return await call(self.service.list_shops())

    async def switch_shop(self, client_id: str, on: bool, name: Optional[str] = None) -> Dict[str, Any]:
        return await call(self.service.switch_shop(client_id, on, name))

    async def list_pickups(self, client_id: str) -> List[Dict[str, Any]]:
        return await call(self.service.list_pickups(client_id))

    async def map_pickup(self, client_id: str, location_id: str, request: PickupMappingRequest) -> Dict[str, Any]:
        return await call(self.service.map_pickup(client_id, location_id, request))

    async def product(self, client_id: str, sku: str, location_id: Optional[str]) -> Any:
        return await call(self.service.product(client_id, sku, location_id))

    async def products(self, client_id: str, skus: Optional[str], location_id: Optional[str], cursor: Optional[str],
                       limit: int, updated_since: Optional[str]) -> Any:
        if skus is None:
            # No `skus`: the shop's whole product list, a page at a time (their note, section 2.2a).
            if updated_since:
                try:
                    datetime.fromisoformat(updated_since.replace("Z", "+00:00"))
                except ValueError:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                        detail="`updated_since` must be a date-time, e.g. 2026-11-01T00:00:00Z")
            return await call(self.service.list_products(client_id, cursor, limit, updated_since, location_id))
        wanted = list(dict.fromkeys(s.strip() for s in skus.split(",") if s.strip()))
        if not wanted:  # an empty `skus=` is a mistake, not "all products" (section 2.2)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Give at least one SKU in `skus`")
        return await call(self.service.products(client_id, wanted, location_id))

    async def search_products(self, client_id: str, q: str, limit: int) -> Any:
        return await call(self.service.search_products(client_id, q, limit))

    async def list_parcels(self, client_id: Optional[str], state: Optional[str], limit: int, offset: int) -> Dict[str, Any]:
        return await call(self.service.list_parcels(client_id, state, limit, offset))

    async def get_parcel(self, parcel_id: str) -> Dict[str, Any]:
        return await call(self.service.get_parcel(parcel_id))

    async def book_again(self, parcel_id: str) -> Dict[str, Any]:
        await call(self.service.book(parcel_id, again=True))
        return await self.get_parcel(parcel_id)

    async def record_cash(self, parcel_id: str, request: CashCollectedRequest) -> Dict[str, Any]:
        await call(self.service.record_cash(parcel_id, request))
        return await self.get_parcel(parcel_id)


inventory_controller = InventoryController()
