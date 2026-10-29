from typing import Any, Dict, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http


class IThinkWarehouseRepository:
    """iThink warehouse, state and city endpoints."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def get_states(self, country_id: int) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.STATES, {"country_id": str(country_id)})

    async def get_cities(self, state_id: int) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.CITIES, {"state_id": str(state_id)})

    async def list_warehouses(self) -> Dict[str, Any]:
        # Undocumented but works: without warehouse_id iThink returns every warehouse of the account.
        return await self.http.post(IThinkEndpoints.WAREHOUSE_GET, {})

    async def get_warehouse(self, warehouse_id: int) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.WAREHOUSE_GET, {"warehouse_id": str(warehouse_id)})

    async def add_warehouse(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.WAREHOUSE_ADD, data)
