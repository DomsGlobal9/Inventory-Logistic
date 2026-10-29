from datetime import date
from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_remittance_app.schemas import RemittanceDetailsResponse, RemittanceListResponse
from src.ithink_app.ithink_remittance_app.services import IThinkRemittanceService, ithink_remittance_service


class IThinkRemittanceController:
    def __init__(self, service: IThinkRemittanceService = ithink_remittance_service):
        self.service = service

    async def list_remittances(self, day: date) -> RemittanceListResponse:
        return RemittanceListResponse(**await call_ithink(self.service.list_remittances(day)))

    async def remittance_details(self, day: date) -> RemittanceDetailsResponse:
        return RemittanceDetailsResponse(**await call_ithink(self.service.remittance_details(day)))


ithink_remittance_controller = IThinkRemittanceController()
