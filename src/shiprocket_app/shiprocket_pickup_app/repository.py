from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketPickupRepository:
    """Shiprocket pickup address endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def get_pickup_locations(self) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.PICKUP_LOCATIONS)

    async def add_pickup_location(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.ADD_PICKUP_LOCATION, json=payload)
