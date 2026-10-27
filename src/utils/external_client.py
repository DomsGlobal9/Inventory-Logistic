import logging
from typing import Dict, List, Optional
import httpx
from src.utils.formatters import format_name

logger = logging.getLogger(__name__)


class ExternalPostalClient:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=5.0),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
                headers={"User-Agent": "ScaleezyLogistics/1.0"},
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def fetch_pincode_details(self, pincode: str) -> Optional[dict]:
        url = f"{self.base_url}/{pincode}"
        client = await self._get_client()

        try:
            response = await client.get(url)
        except httpx.RequestError as exc:
            logger.error("Network error when calling external postal API for %s: %s", pincode, exc)
            raise RuntimeError(f"Unable to reach external postal service provider: {exc}") from exc

        if response.status_code != 200:
            logger.error("External postal API returned HTTP %s for %s", response.status_code, pincode)
            raise RuntimeError(f"External postal service returned HTTP status {response.status_code}")

        try:
            payload = response.json()
        except Exception as exc:
            logger.error("Failed to parse JSON response from external postal API: %s", exc)
            raise RuntimeError("Invalid response received from external postal service") from exc

        if not payload or not isinstance(payload, list) or len(payload) == 0:
            return None

        result_item = payload[0]
        status = result_item.get("Status")
        message = result_item.get("Message", "")
        post_offices_raw = result_item.get("PostOffice") or []

        if status != "Success" or not post_offices_raw:
            return None

        formatted_offices: List[Dict] = []
        primary_district = None
        primary_state = None
        primary_country = "India"

        for po in post_offices_raw:
            district = format_name(po.get("District"))
            state = format_name(po.get("State"))
            country = (po.get("Country") or "India").strip()

            if not primary_district and district:
                primary_district = district
            if not primary_state and state:
                primary_state = state
            if country:
                primary_country = country

            formatted_offices.append({
                "name": (po.get("Name") or "").strip(),
                "branch_type": po.get("BranchType"),
                "delivery_status": po.get("DeliveryStatus"),
                "circle": format_name(po.get("Circle")),
                "district": district,
                "division": format_name(po.get("Division")),
                "region": format_name(po.get("Region")),
                "block": format_name(po.get("Block")),
                "state": state,
                "country": country,
                "pincode": po.get("Pincode"),
                "latitude": None,
                "longitude": None,
            })

        return {
            "pincode": pincode,
            "state": primary_state,
            "district": primary_district,
            "country": primary_country,
            "block": None,
            "blocks": None,
            "state_lgd": None,
            "district_lgd": None,
            "districts": None,
            "total_offices": len(formatted_offices),
            "post_offices": formatted_offices,
            "message": message,
            "source": "external",
        }
