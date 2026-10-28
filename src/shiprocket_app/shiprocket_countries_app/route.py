from typing import Annotated
from fastapi import APIRouter, Path
from src.shiprocket_app.shiprocket_countries_app.controller import shiprocket_countries_controller
from src.shiprocket_app.shiprocket_countries_app.schemas import CountryListResponse, PostcodeDetails, ZoneListResponse

# Location lookups: /shiprocket/countries, /shiprocket/countries/{id}/zones, /shiprocket/postcodes/{postcode}
router = APIRouter(tags=["Shiprocket Countries & Locality"])


@router.get("/countries", response_model=CountryListResponse, summary="Countries Shiprocket supports")
async def list_countries():
    return await shiprocket_countries_controller.list_countries()


@router.get("/countries/{country_id}/zones", response_model=ZoneListResponse, summary="States / zones of a country")
async def list_zones(country_id: Annotated[int, Path(..., ge=1, description="Country ID from /countries (India = 99)")]):
    return await shiprocket_countries_controller.list_zones(country_id)


@router.get("/postcodes/{postcode}", response_model=PostcodeDetails, summary="City, state and localities of a PIN code")
async def get_postcode(postcode: Annotated[str, Path(..., pattern=r"^\d{6}$", description="6-digit PIN code")]):
    return await shiprocket_countries_controller.get_postcode(postcode)
