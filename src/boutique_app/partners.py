"""Registering a boutique's pickup with every courier partner, behind one small interface
(swapped for a fake in tests). Free calls only: nothing here is charged."""
import re
from typing import Any, Dict, Optional, Sequence, Set, Tuple
from src.ithink_app.ithink_warehouse_app.schemas import AddWarehouseRequest
from src.ithink_app.ithink_warehouse_app.services import ithink_warehouse_service
from src.shiprocket_app.shiprocket_pickup_app.schemas import AddPickupLocationRequest
from src.shiprocket_app.shiprocket_pickup_app.services import shiprocket_pickup_service

INDIA_ITHINK = 101


def _key(text: Optional[str]) -> str:
    """Names compared loosely: 'Andhra  Pradesh' = 'andhra pradesh' = 'ANDHRA-PRADESH'."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower().replace("&", "and"))


def _loose(text: Optional[str]) -> str:
    """Tiruchirappalli = Tiruchirapally: double letters and y / i are not told apart."""
    return re.sub(r"(.)\1+", r"\1", _key(text).replace("y", "i"))


class PickupMatchError(ValueError):
    """iThink's lists have no state or city by that name: a person picks the IDs."""


class PickupPartners:
    async def shiprocket_names(self) -> Set[str]:
        answer = await shiprocket_pickup_service.list_pickup_locations()
        return {str(row.get("pickup_location") or "").strip().lower() for row in answer.get("pickup_locations", [])}

    async def shiprocket_verified(self) -> Set[str]:
        """The names of the pickup addresses whose phone Shiprocket has verified."""
        answer = await shiprocket_pickup_service.list_pickup_locations()
        return {str(row.get("pickup_location") or "").strip().lower() for row in answer.get("pickup_locations", []) if row.get("phone_verified")}

    async def add_shiprocket(self, name: str, pickup: Dict[str, Any]) -> Dict[str, Any]:
        """{"pickup_location": name, "phone_verified": bool}"""
        answer = await shiprocket_pickup_service.add_pickup_location(AddPickupLocationRequest(
            pickup_location=name, name=pickup["contact_name"], email=pickup["email"], phone=pickup["phone"],
            address=pickup["address"], address_2=pickup.get("address_2") or None, city=pickup["city"],
            state=pickup["state"], country="India", pin_code=pickup["pincode"]))
        location = answer.get("pickup_location") or {}
        return {"pickup_location": location.get("pickup_location") or name,
                "phone_verified": bool(location.get("phone_verified"))}

    async def ithink_ids(self, state: str, city: str, others: Sequence[str] = ()) -> Tuple[int, int]:
        """iThink's state and city IDs for these names. `others`: what else the place is called, tried in this order."""
        states = (await ithink_warehouse_service.list_states(INDIA_ITHINK)).get("states", [])
        state_id = next((s["id"] for s in states if _key(s["name"]) == _key(state)), None)
        if not state_id:
            raise PickupMatchError(f"iThink has no state called '{state}': choose iThink's state and city, then retry.")
        cities = (await ithink_warehouse_service.list_cities(state_id)).get("cities", [])
        city_id = None
        for key in (_key, _loose):  # as it is written, then with another spelling
            by_name = {key(c["name"]): c["id"] for c in reversed(cities)}
            city_id = city_id or next((by_name[key(name)] for name in (city, *others) if key(name) in by_name), None)
        if not city_id:
            raise PickupMatchError(f"iThink has no city called '{city}' in {state}: choose iThink's city, then retry.")
        return state_id, city_id

    async def add_ithink(self, company: str, pickup: Dict[str, Any], state_id: int, city_id: int) -> int:
        answer = await ithink_warehouse_service.add_warehouse(AddWarehouseRequest(
            company_name=company[:100], address1=pickup["address"], address2=pickup.get("address_2") or None,
            mobile=pickup["phone"], pincode=pickup["pincode"], city_id=city_id, state_id=state_id,
            country_id=INDIA_ITHINK))
        warehouse_id = answer.get("warehouse_id")
        if not warehouse_id:
            raise ValueError(answer.get("message") or "iThink did not return a warehouse ID")
        return int(warehouse_id)

    async def ithink_status(self, warehouse_id: int) -> str:
        """'approved' or 'pending', as iThink says."""
        return str((await ithink_warehouse_service.get_warehouse(warehouse_id)).get("status") or "").lower()


pickup_partners = PickupPartners()
