from typing import Any, Awaitable
from src.shiprocket_app.shiprocket_errors import to_http_exception
from src.shiprocket_app.shiprocket_orders_app.services import ShiprocketOrdersService, shiprocket_orders_service
from src.shiprocket_app.shiprocket_orders_app.schemas import (
    ActionResponse,
    BulkActionResponse,
    BulkUpdateDeliveryAddressRequest,
    CancelOrdersRequest,
    ChangePickupLocationRequest,
    CreateOrderResponse,
    OrderDetail,
    OrderListQuery,
    OrderListResponse,
    OrderRequest,
    UpdateDeliveryAddressRequest,
    UpdateOrderResponse,
)


async def _call(task: Awaitable[Any]) -> Any:
    try:
        return await task
    except Exception as exc:
        raise to_http_exception(exc)


class ShiprocketOrdersController:
    def __init__(self, service: ShiprocketOrdersService = shiprocket_orders_service):
        self.service = service

    async def create_order(self, request: OrderRequest) -> CreateOrderResponse:
        return CreateOrderResponse(**await _call(self.service.create_order(request)))

    async def update_order(self, request: OrderRequest) -> UpdateOrderResponse:
        return UpdateOrderResponse(**await _call(self.service.update_order(request)))

    async def cancel_orders(self, request: CancelOrdersRequest) -> ActionResponse:
        return ActionResponse(**await _call(self.service.cancel_orders(request.order_ids)))

    async def change_pickup_location(self, request: ChangePickupLocationRequest) -> ActionResponse:
        result = await _call(self.service.change_pickup_location(request.order_ids, request.pickup_location))
        return ActionResponse(**result)

    async def update_delivery_address(self, order_id: int, request: UpdateDeliveryAddressRequest) -> ActionResponse:
        return ActionResponse(**await _call(self.service.update_delivery_address(order_id, request)))

    async def update_delivery_address_bulk(self, request: BulkUpdateDeliveryAddressRequest) -> BulkActionResponse:
        result = await _call(self.service.update_delivery_address_bulk(request.order_ids, request.address))
        return BulkActionResponse(**result)

    async def list_orders(self, query: OrderListQuery) -> OrderListResponse:
        return OrderListResponse(**await _call(self.service.list_orders(query)))

    async def get_order(self, order_id: int) -> OrderDetail:
        return OrderDetail(**await _call(self.service.get_order(order_id)))

    async def export_orders(self) -> ActionResponse:
        return ActionResponse(**await _call(self.service.export_orders()))


shiprocket_orders_controller = ShiprocketOrdersController()
