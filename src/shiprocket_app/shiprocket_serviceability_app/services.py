from typing import Any, Dict, List, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_serviceability_app.repository import ShiprocketServiceabilityRepository
from src.shiprocket_app.shiprocket_serviceability_app.schemas import ServiceabilityQuery


def _to_float(value: Any) -> Optional[float]:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> Optional[int]:
    number = _to_float(value)
    return int(number) if number is not None else None


def _to_bool(value: Any) -> Optional[bool]:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return bool(value)


def _build_params(query: ServiceabilityQuery) -> Dict[str, Any]:
    """Convert our query into the parameters Shiprocket expects (0/1 flags, weight in kg)."""
    params: Dict[str, Any] = {
        "pickup_postcode": query.pickup_postcode,
        "delivery_postcode": query.delivery_postcode,
    }
    if query.order_id is not None:
        params["order_id"] = query.order_id
    if query.cod is not None:
        params["cod"] = 1 if query.cod else 0
    for field in ("weight", "length", "breadth", "height", "declared_value", "mode"):
        value = getattr(query, field)
        if value is not None:
            params[field] = value
    for flag in ("is_return", "qc_check", "only_local", "couriers_type"):
        if getattr(query, flag):
            params[flag] = 1
    return params


def _format_courier(raw: Dict[str, Any], recommended_id: Optional[int]) -> Dict[str, Any]:
    courier_id = _to_int(raw.get("courier_company_id"))
    is_surface = _to_bool(raw.get("is_surface"))
    return {
        "courier_company_id": courier_id,
        "courier_name": raw.get("courier_name") or "",
        "rate": _to_float(raw.get("rate")),
        "freight_charge": _to_float(raw.get("freight_charge")),
        "cod_charges": _to_float(raw.get("cod_charges")),
        "coverage_charges": _to_float(raw.get("coverage_charges")),
        "other_charges": _to_float(raw.get("other_charges")),
        "rto_charges": _to_float(raw.get("rto_charges")),
        "estimated_delivery_days": _to_int(raw.get("estimated_delivery_days")),
        "etd": raw.get("etd") or None,
        "etd_hours": _to_int(raw.get("etd_hours")),
        "mode": None if is_surface is None else ("Surface" if is_surface else "Air"),
        "cod_available": _to_bool(raw.get("cod")),
        "is_hyperlocal": _to_bool(raw.get("is_hyperlocal")),
        "min_weight": _to_float(raw.get("min_weight")),
        "charge_weight": _to_float(raw.get("charge_weight")),
        "rating": _to_float(raw.get("rating")),
        "delivery_performance": _to_float(raw.get("delivery_performance")),
        "pickup_performance": _to_float(raw.get("pickup_performance")),
        "rto_performance": _to_float(raw.get("rto_performance")),
        "tracking_performance": _to_float(raw.get("tracking_performance")),
        "cutoff_time": raw.get("cutoff_time") or None,
        "zone": raw.get("zone") or None,
        "is_recommended": courier_id is not None and courier_id == recommended_id,
    }


def _pick(couriers: List[Dict[str, Any]], key: str) -> Optional[int]:
    candidates = [c for c in couriers if c[key] is not None]
    return min(candidates, key=lambda c: c[key])["courier_company_id"] if candidates else None


class ShiprocketServiceabilityService:
    def __init__(self, repository: Optional[ShiprocketServiceabilityRepository] = None):
        self.repository = repository or ShiprocketServiceabilityRepository()

    def _not_serviceable(self, query: ServiceabilityQuery, message: str) -> Dict[str, Any]:
        return {
            "serviceable": False,
            "pickup_postcode": query.pickup_postcode,
            "delivery_postcode": query.delivery_postcode,
            "currency": "INR",
            "total_couriers": 0,
            "couriers": [],
            "blocked_couriers": [],
            "message": message,
        }

    async def check_serviceability(self, query: ServiceabilityQuery) -> Dict[str, Any]:
        payload = await self.repository.check_serviceability(_build_params(query))
        if not isinstance(payload, dict):
            raise ShiprocketUnavailableError("Unexpected serviceability response from Shiprocket")

        # Shiprocket can report errors with HTTP 200 and {"status": 404, "message": ...} in the body.
        body_status = _to_int(payload.get("status"))
        data = payload.get("data")
        if body_status not in (None, 200) and not isinstance(data, dict):
            message = payload.get("message") or "Shiprocket could not check serviceability"
            if query.order_id is not None:
                raise ShiprocketAPIError(body_status, message, payload)
            return self._not_serviceable(query, message)

        if not isinstance(data, dict):
            raise ShiprocketUnavailableError("Unexpected serviceability response from Shiprocket")

        recommended_id = _to_int(data.get("recommended_courier_company_id"))
        couriers = [
            _format_courier(c, recommended_id)
            for c in data.get("available_courier_companies") or []
            if not _to_bool(c.get("blocked"))
        ]
        couriers.sort(key=lambda c: (c["rate"] is None, c["rate"] or 0))
        blocked = [
            {
                "courier_company_id": _to_int(b.get("courier_company_id")),
                "courier_name": b.get("courier_name"),
                "block_reason": b.get("block_reason"),
            }
            for b in data.get("blocked_courier_companies") or []
        ]

        if not couriers:
            result = self._not_serviceable(query, payload.get("message") or "No courier is available for this route")
            result["blocked_couriers"] = blocked
            return result

        return {
            "serviceable": True,
            "pickup_postcode": query.pickup_postcode,
            "delivery_postcode": query.delivery_postcode,
            "currency": payload.get("currency") or "INR",
            "total_couriers": len(couriers),
            "recommended_courier_id": recommended_id,
            "cheapest_courier_id": _pick(couriers, "rate"),
            "fastest_courier_id": _pick(couriers, "etd_hours"),
            "couriers": couriers,
            "blocked_couriers": blocked,
            "message": f"{len(couriers)} courier(s) available",
        }


shiprocket_serviceability_service = ShiprocketServiceabilityService()
