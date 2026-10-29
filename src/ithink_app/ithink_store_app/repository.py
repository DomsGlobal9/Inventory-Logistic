from typing import Any, Dict, List, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http
from src.ithink_app.ithink_store_app.schemas import StoreOrderListQuery


class IThinkStoreRepository:
    """iThink store (connected sales channel) endpoints."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def get_stores(self, store_id: Optional[int]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.STORES, {"store_id": str(store_id)} if store_id else {})

    async def get_order_list(self, query: StoreOrderListQuery) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.STORE_ORDER_LIST, {
            "platform_id": str(query.platform_id),
            "start_date": query.start_date.isoformat(),
            "end_date": query.end_date.isoformat(),
        })

    async def get_order_details(self, platform_id: int, order_numbers: List[str]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.STORE_ORDER_DETAILS, {
            "platform_id": str(platform_id),
            "order_no_list": ",".join(order_numbers),
        })
