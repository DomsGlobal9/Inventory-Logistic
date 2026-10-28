from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_returns_app.services import ShiprocketReturnsService, shiprocket_returns_service
from src.shiprocket_app.shiprocket_returns_app.schemas import (
    CreateReturnRequest,
    CreateReturnResponse,
    ReturnListQuery,
    ReturnListResponse,
)


class ShiprocketReturnsController:
    def __init__(self, service: ShiprocketReturnsService = shiprocket_returns_service):
        self.service = service

    async def create_return(self, request: CreateReturnRequest) -> CreateReturnResponse:
        return CreateReturnResponse(**await call_shiprocket(self.service.create_return(request)))

    async def list_returns(self, query: ReturnListQuery) -> ReturnListResponse:
        return ReturnListResponse(**await call_shiprocket(self.service.list_returns(query)))


shiprocket_returns_controller = ShiprocketReturnsController()
