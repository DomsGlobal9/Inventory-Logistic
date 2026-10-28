from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_pickup_app.repository import ShiprocketPickupRepository
from src.shiprocket_app.shiprocket_pickup_app.schemas import AddPickupLocationRequest


def _to_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return bool(value)


def _format_location(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": raw.get("id"),
        # The list endpoint calls it pickup_location; the add endpoint returns it as pickup_code.
        "pickup_location": raw.get("pickup_location") or raw.get("pickup_code"),
        "name": raw.get("name"),
        "email": raw.get("email"),
        "phone": str(raw["phone"]) if raw.get("phone") is not None else None,
        "address": raw.get("address"),
        "address_2": raw.get("address_2") or None,
        "city": raw.get("city"),
        "state": raw.get("state"),
        "country": raw.get("country"),
        "pin_code": str(raw["pin_code"]) if raw.get("pin_code") is not None else None,
        "lat": str(raw["lat"]) if raw.get("lat") is not None else None,
        "long": str(raw["long"]) if raw.get("long") is not None else None,
        "status": raw.get("status"),
        "phone_verified": _to_bool(raw.get("phone_verified")),
        "is_primary_location": _to_bool(raw.get("is_primary_location")),
    }


class ShiprocketPickupService:
    def __init__(self, repository: Optional[ShiprocketPickupRepository] = None):
        self.repository = repository or ShiprocketPickupRepository()

    async def list_pickup_locations(self) -> Dict[str, Any]:
        payload = await self.repository.get_pickup_locations()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise ShiprocketUnavailableError("Unexpected pickup locations response from Shiprocket")

        locations = [_format_location(loc) for loc in data.get("shipping_address") or []]
        return {
            "company_name": data.get("company_name"),
            "total": len(locations),
            "allow_more": _to_bool(data.get("allow_more")),
            "pickup_locations": locations,
        }

    async def add_pickup_location(self, request: AddPickupLocationRequest) -> Dict[str, Any]:
        body = request.model_dump(exclude_none=True)
        payload = await self.repository.add_pickup_location(body)
        if not isinstance(payload, dict) or not isinstance(payload.get("address"), dict):
            raise ShiprocketUnavailableError("Unexpected add pickup location response from Shiprocket")

        location = _format_location(payload["address"])
        return {
            "success": bool(payload.get("success", True)),
            "pickup_id": payload.get("pickup_id") or location["id"],
            "company_name": payload.get("company_name"),
            "pickup_location": location,
            "message": f"Pickup location '{request.pickup_location}' added successfully",
        }


shiprocket_pickup_service = ShiprocketPickupService()
