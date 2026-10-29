from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_rates_app.schemas import PincodeCheckResponse, ZoneRateQuery, ZoneRateResponse
from src.ithink_app.ithink_rates_app.services import IThinkRatesService, ithink_rates_service


class IThinkRatesController:
    def __init__(self, service: IThinkRatesService = ithink_rates_service):
        self.service = service

    async def check_pincode(self, pincode: str) -> PincodeCheckResponse:
        return PincodeCheckResponse(**await call_ithink(self.service.check_pincode(pincode)))

    async def zone_rates(self, query: ZoneRateQuery) -> ZoneRateResponse:
        return ZoneRateResponse(**await call_ithink(self.service.zone_rates(query)))


ithink_rates_controller = IThinkRatesController()
