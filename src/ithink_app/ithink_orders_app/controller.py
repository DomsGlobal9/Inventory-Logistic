from typing import List
from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_orders_app.schemas import (
    AwbListResponse,
    AwbWindowQuery,
    CancelOrdersResponse,
    CreateOrderRequest,
    CreateOrderResponse,
    OrderCountQuery,
    OrderCountResponse,
    OrderListResponse,
    OrderQuery,
    SyncOrderRequest,
    SyncOrderResponse,
    TrackingResponse,
)
from src.ithink_app.ithink_orders_app.services import IThinkOrdersService, ithink_orders_service
from src.ithink_app.ithink_schemas import MessageResponse


class IThinkOrdersController:
    def __init__(self, service: IThinkOrdersService = ithink_orders_service):
        self.service = service

    async def create_order(self, request: CreateOrderRequest) -> CreateOrderResponse:
        return CreateOrderResponse(**await call_ithink(self.service.create_order(request)))

    async def sync_order(self, request: SyncOrderRequest) -> SyncOrderResponse:
        return SyncOrderResponse(**await call_ithink(self.service.sync_order(request)))

    async def list_orders(self, query: OrderQuery) -> OrderListResponse:
        return OrderListResponse(**await call_ithink(self.service.list_orders(query)))

    async def count_orders(self, query: OrderCountQuery) -> OrderCountResponse:
        return OrderCountResponse(**await call_ithink(self.service.count_orders(query)))

    async def list_awbs(self, query: AwbWindowQuery) -> AwbListResponse:
        return AwbListResponse(**await call_ithink(self.service.list_awbs(query)))

    async def cancel_orders(self, awb_numbers: List[str]) -> CancelOrdersResponse:
        return CancelOrdersResponse(**await call_ithink(self.service.cancel_orders(awb_numbers)))

    async def update_payment(self, awb_number: str) -> MessageResponse:
        return MessageResponse(**await call_ithink(self.service.update_payment(awb_number)))

    async def track(self, awb_numbers: List[str]) -> TrackingResponse:
        return TrackingResponse(**await call_ithink(self.service.track(awb_numbers)))


ithink_orders_controller = IThinkOrdersController()
