from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_warehouse_app.services import IThinkWarehouseService, ithink_warehouse_service
from src.ithink_app.ithink_warehouse_app.schemas import (
    AddWarehouseRequest,
    AddWarehouseResponse,
    CityListResponse,
    StateListResponse,
    Warehouse,
    WarehouseListQuery,
    WarehouseListResponse,
)


class IThinkWarehouseController:
    def __init__(self, service: IThinkWarehouseService = ithink_warehouse_service):
        self.service = service

    async def list_states(self, country_id: int) -> StateListResponse:
        return StateListResponse(**await call_ithink(self.service.list_states(country_id)))

    async def list_cities(self, state_id: int) -> CityListResponse:
        return CityListResponse(**await call_ithink(self.service.list_cities(state_id)))

    async def list_warehouses(self, query: WarehouseListQuery) -> WarehouseListResponse:
        return WarehouseListResponse(**await call_ithink(self.service.list_warehouses(query)))

    async def get_warehouse(self, warehouse_id: int) -> Warehouse:
        return Warehouse(**await call_ithink(self.service.get_warehouse(warehouse_id)))

    async def add_warehouse(self, request: AddWarehouseRequest) -> AddWarehouseResponse:
        return AddWarehouseResponse(**await call_ithink(self.service.add_warehouse(request)))


ithink_warehouse_controller = IThinkWarehouseController()
