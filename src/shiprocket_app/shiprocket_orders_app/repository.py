from typing import Any, Dict, List
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketOrdersRepository:
    """Shiprocket order endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def create_order(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.CREATE_CUSTOM_ORDER, json=payload)

    async def update_order(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.UPDATE_ORDER, json=payload)

    async def cancel_orders(self, order_ids: List[int]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.CANCEL_ORDER, json={"ids": order_ids})

    async def change_pickup_location(self, order_ids: List[int], pickup_location: str) -> Any:
        return await self.auth_service.request(
            "PATCH",
            ShiprocketEndpoints.UPDATE_ORDER_PICKUP_LOCATION,
            json={"order_id": order_ids, "pickup_location": pickup_location},
        )

    async def update_delivery_address(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.UPDATE_DELIVERY_ADDRESS, json=payload)

    async def list_orders(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.ORDERS, params=params)

    async def get_order(self, order_id: int) -> Any:
        return await self.auth_service.request(
            "GET", ShiprocketEndpoints.ORDER_DETAILS, path_params={"order_id": str(order_id)}
        )

    async def export_orders(self) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.EXPORT_ORDERS, json={})
