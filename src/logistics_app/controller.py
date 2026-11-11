import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, Optional
from fastapi import HTTPException, status
from src.config.logistics_config import AFTER_BOOKING_TIMEOUT_SECONDS
from src.inventory_app import partners
from src.logistics_app.services import LogisticsService, UnknownProviderError, logistics_service
from src.logistics_app.schemas import BookShipmentRequest, BookShipmentResponse, QuoteQuery, QuoteResponse

logger = logging.getLogger(__name__)

FollowUp = Callable[[str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


class LogisticsController:
    def __init__(self, service: LogisticsService = logistics_service, follow_up: Optional[FollowUp] = None):
        self.service = service
        # After a booking through this API: ask Shiprocket to collect the parcel and fetch the label.
        # Lives here, not in LogisticsService.book, because the Inventory flow books through the
        # service too and runs its own follow-up.
        self.follow_up = follow_up or partners.after_booking

    async def get_quotes(self, query: QuoteQuery) -> QuoteResponse:
        # Provider failures are reported inside the response, so this never fails because of one provider.
        return QuoteResponse(**await self.service.get_quotes(query))

    async def book(self, request: BookShipmentRequest) -> BookShipmentResponse:
        # Provider errors arrive here already mapped to HTTPException by each connector.
        try:
            booking = await self.service.book(request)
        except UnknownProviderError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if booking.get("booked"):
            booking.update(await self._after_booking(request.provider, booking))
        return BookShipmentResponse(**booking)

    async def _after_booking(self, provider: str, booking: Dict[str, Any]) -> Dict[str, Any]:
        """Pickup request and label. Never fails the booking: it is made and charged already."""
        try:
            extra = await asyncio.wait_for(self.follow_up(provider, booking), AFTER_BOOKING_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            logger.warning("Pickup / label after booking %s timed out", booking.get("order_number"))
            return {"pickup_requested": False if provider == "shiprocket" else None,
                    "follow_up_problem": "Booked, but the pickup request and label took too long: ask for them again."}
        except Exception as exc:  # after_booking does not raise; this guards a replacement that does
            logger.warning("Pickup / label after booking %s failed: %s", booking.get("order_number"), exc)
            return {"follow_up_problem": f"Booked, but the pickup request and label failed: {exc}"}
        found = {"label_url": extra.get("label_url"), "pickup_requested": extra.get("pickup_requested"),
                 "follow_up_problem": extra.get("problem")}
        if extra.get("pickup_scheduled_date") and not booking.get("pickup_scheduled_date"):
            found["pickup_scheduled_date"] = extra["pickup_scheduled_date"]
        if found["pickup_requested"] is False and not found["follow_up_problem"]:
            found["follow_up_problem"] = "Booked, but Shiprocket did not take the pickup request: ask for it again."
        return found


logistics_controller = LogisticsController()
