from typing import Any, Dict, List, Protocol
from src.logistics_app.schemas import BookShipmentRequest, Quote, QuoteQuery


class LogisticsProvider(Protocol):
    """What every provider connector implements. Tracking / cancel methods are added in later phases."""

    code: str  # "shiprocket", "ithink", ...

    async def quote(self, query: QuoteQuery) -> List[Quote]: ...

    async def book(self, request: BookShipmentRequest) -> Dict[str, Any]:
        """Create the order with this partner and book the chosen courier (charged). Returns BookShipmentResponse fields."""
        ...
