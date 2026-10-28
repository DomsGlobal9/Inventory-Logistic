from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_countries_app.services import ShiprocketCountriesService, shiprocket_countries_service
from src.shiprocket_app.shiprocket_countries_app.schemas import CountryListResponse, PostcodeDetails, ZoneListResponse


class ShiprocketCountriesController:
    def __init__(self, service: ShiprocketCountriesService = shiprocket_countries_service):
        self.service = service

    async def list_countries(self) -> CountryListResponse:
        return CountryListResponse(**await call_shiprocket(self.service.list_countries()))

    async def list_zones(self, country_id: int) -> ZoneListResponse:
        return ZoneListResponse(**await call_shiprocket(self.service.list_zones(country_id)))

    async def get_postcode(self, postcode: str) -> PostcodeDetails:
        return PostcodeDetails(**await call_shiprocket(self.service.get_postcode(postcode)))


shiprocket_countries_controller = ShiprocketCountriesController()
