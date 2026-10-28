from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketShipmentsRepository:
    """Shiprocket shipment endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def list_shipments(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.SHIPMENTS, params=params)

    async def get_shipment(self, shipment_id: int) -> Any:
        return await self.auth_service.request(
            "GET", ShiprocketEndpoints.SHIPMENT_DETAILS, path_params={"shipment_id": str(shipment_id)}
        )
