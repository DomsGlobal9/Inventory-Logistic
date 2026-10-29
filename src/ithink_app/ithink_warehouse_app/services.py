import math
from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_client import IThinkAPIError, IThinkUnavailableError
from src.ithink_app.ithink_warehouse_app.repository import IThinkWarehouseRepository
from src.ithink_app.ithink_warehouse_app.schemas import AddWarehouseRequest, WarehouseListQuery
from src.shiprocket_app.shiprocket_parsers import to_int, to_str
from src.utils.formatters import format_name


def _rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    data = payload.get("data")
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _format_warehouse(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": to_int(raw.get("id")),
        "company_name": to_str(raw.get("company_name")),
        "mobile": to_str(raw.get("mobile")),
        "address1": to_str(raw.get("address1")),
        "address2": to_str(raw.get("address2")),
        "pincode": to_str(raw.get("pincode")),
        "city": format_name(raw.get("city_name")),
        "state": format_name(raw.get("state_name")),
        "country": to_str(raw.get("country_name")),
        "status": to_str(raw.get("status")),
    }


class IThinkWarehouseService:
    def __init__(self, repository: Optional[IThinkWarehouseRepository] = None):
        self.repository = repository or IThinkWarehouseRepository()

    async def list_states(self, country_id: int) -> Dict[str, Any]:
        rows = _rows(await self.repository.get_states(country_id))
        states = [{"id": to_int(r.get("id")), "name": format_name(r.get("state_name"))} for r in rows]
        states = sorted((s for s in states if s["id"] and s["name"]), key=lambda s: s["name"])
        return {"country_id": country_id, "total": len(states), "states": states}

    async def list_cities(self, state_id: int) -> Dict[str, Any]:
        rows = _rows(await self.repository.get_cities(state_id))
        cities = [{"id": to_int(r.get("id")), "name": format_name(r.get("city_name"))} for r in rows]
        cities = sorted((c for c in cities if c["id"] and c["name"]), key=lambda c: c["name"])
        return {"state_id": state_id, "total": len(cities), "cities": cities}

    async def list_warehouses(self, query: WarehouseListQuery) -> Dict[str, Any]:
        try:
            rows = _rows(await self.repository.list_warehouses())
        except IThinkAPIError as exc:
            # An account with no warehouse answers "Invalid Warehouse ID".
            if "invalid warehouse" not in exc.message.lower():
                raise
            rows = []
        warehouses = [_format_warehouse(r) for r in rows]
        if query.search:
            needle = query.search.strip().lower()
            warehouses = [w for w in warehouses if needle in " ".join(str(w[k] or "") for k in ("id", "company_name", "pincode", "city", "state")).lower()]
        # Approved first, then newest (highest ID) first.
        warehouses.sort(key=lambda w: ((w["status"] or "").lower() != "approved", -(w["id"] or 0)))

        total = len(warehouses)
        total_pages = max(math.ceil(total / query.per_page), 1)
        start = (query.page - 1) * query.per_page
        page_items = warehouses[start:start + query.per_page]
        return {
            "warehouses": page_items,
            "pagination": {
                "total": total, "count": len(page_items), "per_page": query.per_page, "current_page": query.page,
                "total_pages": total_pages, "has_next": query.page < total_pages, "total_known": True,
            },
        }

    async def get_warehouse(self, warehouse_id: int) -> Dict[str, Any]:
        rows = _rows(await self.repository.get_warehouse(warehouse_id))
        if not rows:
            raise IThinkUnavailableError("Unexpected warehouse response from iThink")
        return _format_warehouse(rows[0])

    async def add_warehouse(self, request: AddWarehouseRequest) -> Dict[str, Any]:
        data = {key: str(value) for key, value in request.model_dump(exclude_none=True).items()}
        payload = await self.repository.add_warehouse(data)
        return {
            "success": True,
            "warehouse_id": to_int(payload.get("warehouse_id")),
            "message": to_str(payload.get("html_message")) or "Warehouse added. Awaiting iThink approval.",
        }


ithink_warehouse_service = IThinkWarehouseService()
