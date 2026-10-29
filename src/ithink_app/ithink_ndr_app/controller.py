from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_ndr_app.schemas import NdrRequest, NdrResponse
from src.ithink_app.ithink_ndr_app.services import IThinkNdrService, ithink_ndr_service


class IThinkNdrController:
    def __init__(self, service: IThinkNdrService = ithink_ndr_service):
        self.service = service

    async def add_actions(self, request: NdrRequest) -> NdrResponse:
        return NdrResponse(**await call_ithink(self.service.add_actions(request)))


ithink_ndr_controller = IThinkNdrController()
