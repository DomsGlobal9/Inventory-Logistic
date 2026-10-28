from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_shipments_app.services import ShiprocketShipmentsService, shiprocket_shipments_service
from src.shiprocket_app.shiprocket_shipments_app.schemas import ShipmentDetail, ShipmentListQuery, ShipmentListResponse


class ShiprocketShipmentsController:
    def __init__(self, service: ShiprocketShipmentsService = shiprocket_shipments_service):
        self.service = service

    async def list_shipments(self, query: ShipmentListQuery) -> ShipmentListResponse:
        return ShipmentListResponse(**await call_shiprocket(self.service.list_shipments(query)))

    async def get_shipment(self, shipment_id: int) -> ShipmentDetail:
        return ShipmentDetail(**await call_shiprocket(self.service.get_shipment(shipment_id)))


shiprocket_shipments_controller = ShiprocketShipmentsController()
