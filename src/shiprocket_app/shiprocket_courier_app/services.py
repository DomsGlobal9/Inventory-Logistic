from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_courier_app.repository import ShiprocketCourierRepository
from src.shiprocket_app.shiprocket_parsers import to_int, to_str


class ShiprocketCourierService:
    def __init__(self, repository: Optional[ShiprocketCourierRepository] = None):
        self.repository = repository or ShiprocketCourierRepository()

    async def assign_awb(self, shipment_id: int, courier_id: Optional[int] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {"shipment_id": shipment_id}
        if courier_id:
            body["courier_id"] = courier_id
        payload = await self.repository.assign_awb(body)
        if not isinstance(payload, dict):
            raise ShiprocketUnavailableError("Unexpected AWB assign response from Shiprocket")

        response = payload.get("response") if isinstance(payload.get("response"), dict) else {}
        data = response.get("data") if isinstance(response.get("data"), dict) else {}
        awb = to_str(data.get("awb_code"))
        assigned = to_int(payload.get("awb_assign_status")) == 1 and bool(awb)
        # On failure Shiprocket explains in data.awb_assign_error (e.g. low wallet balance, courier not serviceable).
        error = to_str(data.get("awb_assign_error")) or to_str(payload.get("message"))
        return {
            "assigned": assigned,
            "shipment_id": to_int(data.get("shipment_id")) or shipment_id,
            "order_id": to_int(data.get("order_id")),
            "awb_code": awb,
            "courier_id": to_int(data.get("courier_company_id")) or courier_id,
            "courier_name": to_str(data.get("courier_name")),
            "pickup_scheduled_date": to_str(data.get("pickup_scheduled_date")),
            "message": f"AWB {awb} assigned" if assigned else (error or "Shiprocket did not assign an AWB"),
        }


shiprocket_courier_service = ShiprocketCourierService()
