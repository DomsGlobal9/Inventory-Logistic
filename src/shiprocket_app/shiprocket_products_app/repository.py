from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketProductsRepository:
    """Shiprocket product catalogue and inventory endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def list_products(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.PRODUCTS, params=params)

    async def get_product(self, product_id: int) -> Any:
        return await self.auth_service.request(
            "GET", ShiprocketEndpoints.PRODUCT_DETAILS, path_params={"product_id": str(product_id)}
        )

    async def list_inventory(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.INVENTORY, params=params)
