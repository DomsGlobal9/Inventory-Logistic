import re
from datetime import date
from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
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


    async def generate_pickup(self, shipment_id: int) -> Dict[str, Any]:
        """Ask the courier to collect a booked shipment. Free; Shiprocket answers with the pickup date."""
        payload = await self.repository.generate_pickup({"shipment_id": [shipment_id]})
        if not isinstance(payload, dict):
            raise ShiprocketUnavailableError("Unexpected pickup response from Shiprocket")
        response = payload.get("response") if isinstance(payload.get("response"), dict) else {}
        scheduled = to_int(payload.get("pickup_status")) == 1
        return {
            "scheduled": scheduled,
            "pickup_scheduled_date": to_str(response.get("pickup_scheduled_date")),
            "message": to_str(response.get("data")) or to_str(payload.get("message")) or "",
        }

    async def generate_label(self, shipment_id: int) -> Dict[str, Any]:
        """The label PDF of a booked shipment (Shiprocket keeps it at a public link)."""
        payload = await self.repository.generate_label({"shipment_id": [shipment_id]})
        if not isinstance(payload, dict):
            raise ShiprocketUnavailableError("Unexpected label response from Shiprocket")
        url = to_str(payload.get("label_url"))
        return {"created": bool(url) and to_int(payload.get("label_created")) == 1, "label_url": url,
                "message": to_str(payload.get("response")) or to_str(payload.get("message")) or ""}

    async def failed_delivery(self, awb: str, action: str, day: Optional[date] = None, remark: Optional[str] = None,
                              phone: Optional[str] = None, address: Optional[str] = None) -> Dict[str, Any]:
        """After a failed delivery: `reattempt` (on a day) or `return` (bring it back). Accepted only when Shiprocket
        says so; its own documented answer is spelled "Data Updated Sucessfully"."""
        again = action == "reattempt"
        body = {"action": "re-attempt" if again else "return",
                "comments": remark or (f"Please deliver again on {day}" if again else "Please send it back")}
        if again:
            body.update({k: v for k, v in (("deferred_date", day and day.isoformat()), ("phone", phone), ("address1", address)) if v})
        try:
            payload = await self.repository.ndr_action(awb, body)
        except ShiprocketAPIError as exc:
            if exc.status_code not in (400, 404, 409, 422):
                raise
            return {"accepted": False, "message": exc.message}
        payload = payload if isinstance(payload, dict) else {}
        status = str(payload.get("status") or "")
        return {"accepted": bool(re.search(r"\bsuc+ess", status, re.IGNORECASE)), "message": to_str(payload.get("message")) or status}

    async def track_awb(self, awb: str) -> Dict[str, Any]:
        """Where a shipment is: Shiprocket's current status text and its latest scans."""
        payload = await self.repository.track_awb(awb)
        data = payload.get("tracking_data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise ShiprocketUnavailableError("Unexpected tracking response from Shiprocket")
        tracks = data.get("shipment_track") if isinstance(data.get("shipment_track"), list) else []
        track = tracks[0] if tracks and isinstance(tracks[0], dict) else {}
        activities = data.get("shipment_track_activities") if isinstance(data.get("shipment_track_activities"), list) else []
        latest = activities[0] if activities and isinstance(activities[0], dict) else {}
        return {
            "awb": awb,
            "current_status": to_str(track.get("current_status")) or to_str(latest.get("sr-status-label")),
            "status_time": to_str(latest.get("date")) or to_str(track.get("delivered_date")) or to_str(track.get("updated_time_stamp")),
            "delivered_date": to_str(track.get("delivered_date")),
            "activity": to_str(latest.get("activity")),
            "error": to_str(data.get("error")),
        }


shiprocket_courier_service = ShiprocketCourierService()
