from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError
from src.shiprocket_app.shiprocket_parsers import to_bool, to_int, to_str
from src.shiprocket_app.shiprocket_schemas import data_list
from src.shiprocket_app.shiprocket_countries_app.repository import ShiprocketCountriesRepository


class ShiprocketCountriesService:
    def __init__(self, repository: Optional[ShiprocketCountriesRepository] = None):
        self.repository = repository or ShiprocketCountriesRepository()

    async def list_countries(self) -> Dict[str, Any]:
        countries = [
            {
                "id": to_int(c.get("id")),
                "name": to_str(c.get("name")),
                "iso_code_2": to_str(c.get("iso_code_2")),
                "iso_code_3": to_str(c.get("iso_code_3")),
                "isd_code": to_str(c.get("isd_code")),
                "postcode_required": to_bool(c.get("postcode_required")),
            }
            for c in data_list(await self.repository.list_countries())
        ]
        return {"total": len(countries), "countries": countries}

    async def list_zones(self, country_id: int) -> Dict[str, Any]:
        # Unknown countries come back as [{"name": "None"}]
        zones = [
            {"id": to_int(z.get("id")), "code": to_str(z.get("code")), "state_code": to_str(z.get("state_code")), "name": to_str(z.get("name"))}
            for z in data_list(await self.repository.list_zones(country_id))
            if z.get("id") is not None
        ]
        if not zones:
            raise ShiprocketAPIError(404, f"No zones found for country {country_id}")
        return {"country_id": country_id, "total": len(zones), "zones": zones}

    async def get_postcode(self, postcode: str) -> Dict[str, Any]:
        try:
            payload = await self.repository.get_postcode(postcode)
        except ShiprocketAPIError as exc:
            # Shiprocket: 403 "Mapped City-State details not found" — the postcode is unknown, not an auth problem.
            if exc.status_code in (400, 403, 404):
                raise ShiprocketAPIError(404, f"Postcode {postcode} not found", exc.payload) from exc
            raise

        details = payload.get("postcode_details") if isinstance(payload, dict) else None
        # Unknown postcodes can also "succeed" with placeholder data and an empty country.
        if not isinstance(details, dict) or not to_str(details.get("country")):
            raise ShiprocketAPIError(404, f"Postcode {postcode} not found")
        localities = details.get("locality") or []
        return {
            "postcode": to_str(details.get("postcode")) or postcode,
            "city": to_str(details.get("city")),
            "state": to_str(details.get("state")),
            "state_code": to_str(details.get("state_code")),
            "country": to_str(details.get("country")),
            "localities": [str(loc) for loc in localities] if isinstance(localities, list) else [],
            "latitude": to_str(details.get("latitude")),
            "longitude": to_str(details.get("longitude")),
        }


shiprocket_countries_service = ShiprocketCountriesService()
