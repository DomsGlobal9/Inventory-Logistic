from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_courier_app.schemas import AssignAwbRequest, AssignAwbResponse
from src.shiprocket_app.shiprocket_courier_app.services import ShiprocketCourierService, shiprocket_courier_service


class ShiprocketCourierController:
    def __init__(self, service: ShiprocketCourierService = shiprocket_courier_service):
        self.service = service

    async def assign_awb(self, request: AssignAwbRequest) -> AssignAwbResponse:
        return AssignAwbResponse(**await call_shiprocket(self.service.assign_awb(request.shipment_id, request.courier_id)))


shiprocket_courier_controller = ShiprocketCourierController()
