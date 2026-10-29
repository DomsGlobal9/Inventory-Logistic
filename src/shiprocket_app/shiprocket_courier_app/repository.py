from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketCourierRepository:
    """Shiprocket courier booking (AWB assignment)."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def assign_awb(self, payload: Dict[str, Any]) -> Any:
        return await self.auth_service.request("POST", ShiprocketEndpoints.ASSIGN_AWB, json=payload)
