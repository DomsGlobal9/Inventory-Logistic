from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_courier_app.schemas import (
    AssignAwbRequest, AssignAwbResponse, LabelResponse, PickupResponse, ShipmentRef,
)
from src.shiprocket_app.shiprocket_courier_app.services import ShiprocketCourierService, shiprocket_courier_service


class ShiprocketCourierController:
    def __init__(self, service: ShiprocketCourierService = shiprocket_courier_service):
        self.service = service

    async def assign_awb(self, request: AssignAwbRequest) -> AssignAwbResponse:
        return AssignAwbResponse(**await call_shiprocket(self.service.assign_awb(request.shipment_id, request.courier_id)))

    async def generate_pickup(self, request: ShipmentRef) -> PickupResponse:
        return PickupResponse(**await call_shiprocket(self.service.generate_pickup(request.shipment_id)))

    async def generate_label(self, request: ShipmentRef) -> LabelResponse:
        return LabelResponse(**await call_shiprocket(self.service.generate_label(request.shipment_id)))


shiprocket_courier_controller = ShiprocketCourierController()
