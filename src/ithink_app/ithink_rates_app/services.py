from typing import Any, Dict, Optional
from src.ithink_app.ithink_client import IThinkAPIError
from src.ithink_app.ithink_errors import is_no_data
from src.ithink_app.ithink_rates_app.repository import IThinkRatesRepository
from src.ithink_app.ithink_rates_app.schemas import ZoneRateQuery
from src.shiprocket_app.shiprocket_parsers import to_float, to_str


def _num(value: Optional[float]) -> Optional[str]:
    return None if value is None else f"{value:g}"


def build_zone_rate_request(query: ZoneRateQuery) -> Dict[str, Any]:
    data = {
        "from_pincode": query.from_pincode,
        "shipping_weight_kg": _num(query.weight),
        "shipping_length_cms": _num(query.length),
        "shipping_width_cms": _num(query.width),
        "shipping_height_cms": _num(query.height),
        "order_type": query.order_type,
        "payment_method": query.payment,
        "service_type": query.service_type,
        "product_mrp": _num(query.product_mrp),
    }
    return {k: v for k, v in data.items() if v is not None}


def _yes(value: Any) -> bool:
    return str(value or "").strip().upper() == "Y"


class IThinkRatesService:
    def __init__(self, repository: Optional[IThinkRatesRepository] = None):
        self.repository = repository or IThinkRatesRepository()

    async def check_pincode(self, pincode: str) -> Dict[str, Any]:
        try:
            payload = await self.repository.check_pincode(pincode)
        except IThinkAPIError as exc:
            if "not serviceable" in exc.message.lower() or is_no_data(exc):
                return {"pincode": pincode, "serviceable": False, "couriers": [], "message": exc.message}
            raise
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        by_courier = data.get(pincode) if isinstance(data.get(pincode), dict) else {}
        couriers = [
            {
                "courier": name,
                "prepaid": _yes(row.get("prepaid")),
                "cod": _yes(row.get("cod")),
                "pickup": _yes(row.get("pickup")),
                "district": to_str(row.get("district")),
                "state_code": to_str(row.get("state_code")),
                "sort_code": to_str(row.get("sort_code")),
            }
            for name, row in by_courier.items()
            if isinstance(row, dict)
        ]
        serviceable = any(c["prepaid"] or c["cod"] for c in couriers)
        return {"pincode": pincode, "serviceable": serviceable, "couriers": couriers, "message": None}

    async def zone_rates(self, query: ZoneRateQuery) -> Dict[str, Any]:
        payload = await self.repository.get_zone_rates(build_zone_rate_request(query))
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        zones = sorted({zone for rates in data.values() if isinstance(rates, dict) for zone in rates})
        couriers = [
            # A zone the courier doesn't serve comes back as [] instead of a price.
            {"courier": name, "rates": {zone: to_float(rates.get(zone)) if not isinstance(rates.get(zone), list) else None for zone in zones}}
            for name, rates in data.items()
            if isinstance(rates, dict)
        ]
        return {"from_pincode": query.from_pincode, "zones": zones, "couriers": couriers}


ithink_rates_service = IThinkRatesService()
