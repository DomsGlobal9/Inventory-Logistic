from src.shiprocket_app.shiprocket_errors import to_http_exception
from src.shiprocket_app.shiprocket_serviceability_app.services import (
    ShiprocketServiceabilityService,
    shiprocket_serviceability_service,
)
from src.shiprocket_app.shiprocket_serviceability_app.schemas import ServiceabilityQuery, ServiceabilityResponse


class ShiprocketServiceabilityController:
    def __init__(self, service: ShiprocketServiceabilityService = shiprocket_serviceability_service):
        self.service = service

    async def check_serviceability(self, query: ServiceabilityQuery) -> ServiceabilityResponse:
        try:
            result = await self.service.check_serviceability(query)
        except Exception as exc:
            raise to_http_exception(exc)
        return ServiceabilityResponse(**result)


shiprocket_serviceability_controller = ShiprocketServiceabilityController()
