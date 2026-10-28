from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketReturnsRepository:
    """Shiprocket return order endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def create_return(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.CREATE_RETURN_ORDER, json=payload)

    async def list_returns(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.RETURN_ORDERS, params=params)
