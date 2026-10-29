from typing import Any, Dict, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http


class IThinkRatesRepository:
    """iThink pincode serviceability and rate card (per-zone prices from one pickup PIN)."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def check_pincode(self, pincode: str) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.PINCODE_CHECK, {"pincode": pincode})

    async def get_zone_rates(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.RATE_ZONE, data)
