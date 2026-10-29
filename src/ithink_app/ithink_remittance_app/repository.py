from datetime import date
from typing import Any, Dict, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http


class IThinkRemittanceRepository:
    """iThink COD remittance endpoints."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def get_remittance(self, day: date) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.REMITTANCE, {"remittance_date": day.isoformat()})

    async def get_remittance_details(self, day: date) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.REMITTANCE_DETAILS, {"remittance_date": day.isoformat()})
