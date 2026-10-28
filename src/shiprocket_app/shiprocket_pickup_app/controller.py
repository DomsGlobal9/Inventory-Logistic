from src.shiprocket_app.shiprocket_errors import to_http_exception
from src.shiprocket_app.shiprocket_pickup_app.services import ShiprocketPickupService, shiprocket_pickup_service
from src.shiprocket_app.shiprocket_pickup_app.schemas import (
    AddPickupLocationRequest,
    AddPickupLocationResponse,
    PickupLocationListResponse,
)


class ShiprocketPickupController:
    def __init__(self, service: ShiprocketPickupService = shiprocket_pickup_service):
        self.service = service

    async def list_pickup_locations(self) -> PickupLocationListResponse:
        try:
            result = await self.service.list_pickup_locations()
        except Exception as exc:
            raise to_http_exception(exc)
        return PickupLocationListResponse(**result)

    async def add_pickup_location(self, request: AddPickupLocationRequest) -> AddPickupLocationResponse:
        try:
            result = await self.service.add_pickup_location(request)
        except Exception as exc:
            raise to_http_exception(exc)
        return AddPickupLocationResponse(**result)


shiprocket_pickup_controller = ShiprocketPickupController()
