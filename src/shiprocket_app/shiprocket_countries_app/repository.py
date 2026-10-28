from typing import Any
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketCountriesRepository:
    """Shiprocket country, zone and postcode lookup endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def list_countries(self) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.COUNTRIES)

    async def list_zones(self, country_id: int) -> Any:
        return await self.auth_service.request(
            "GET", ShiprocketEndpoints.COUNTRY_ZONES, path_params={"country_id": str(country_id)}
        )

    async def get_postcode(self, postcode: str) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.POSTCODE_DETAILS, params={"postcode": postcode})
