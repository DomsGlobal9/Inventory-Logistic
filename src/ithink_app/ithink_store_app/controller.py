from typing import List, Optional
from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_store_app.schemas import (
    Platform,
    StoreListResponse,
    StoreOrderDetailsResponse,
    StoreOrderListQuery,
    StoreOrderListResponse,
)
from src.ithink_app.ithink_store_app.services import IThinkStoreService, ithink_store_service


class IThinkStoreController:
    def __init__(self, service: IThinkStoreService = ithink_store_service):
        self.service = service

    def list_platforms(self) -> List[Platform]:
        return [Platform(**p) for p in self.service.list_platforms()]

    async def list_stores(self, store_id: Optional[int]) -> StoreListResponse:
        return StoreListResponse(**await call_ithink(self.service.list_stores(store_id)))

    async def list_store_orders(self, query: StoreOrderListQuery) -> StoreOrderListResponse:
        return StoreOrderListResponse(**await call_ithink(self.service.list_store_orders(query)))

    async def store_order_details(self, platform_id: int, order_numbers: List[str]) -> StoreOrderDetailsResponse:
        return StoreOrderDetailsResponse(**await call_ithink(self.service.store_order_details(platform_id, order_numbers)))


ithink_store_controller = IThinkStoreController()
