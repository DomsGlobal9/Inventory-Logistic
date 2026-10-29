from typing import Any, Dict, Optional
from src.config.ithink_config import ITHINK_TRACK_BASE_URL, IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http


class IThinkOrdersRepository:
    """iThink order endpoints (create, sync, lookups, cancel, payment, tracking)."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def add_order(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_ADD, data)

    async def sync_order(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_SYNC, data)

    async def get_details(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_DETAILS, data)

    async def get_count(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_COUNT, data)

    async def get_awbs(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_AWBS, data)

    async def cancel(self, awb_numbers: str) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_CANCEL, {"awb_numbers": awb_numbers})

    async def update_payment(self, awb_number: str) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_UPDATE_PAYMENT, {"awb_numbers": awb_number})

    async def track(self, awb_numbers: str) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.ORDER_TRACK, {"awb_number_list": awb_numbers}, base_url=ITHINK_TRACK_BASE_URL)
