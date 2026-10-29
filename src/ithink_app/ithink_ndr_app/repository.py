from typing import Any, Dict, List, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http


class IThinkNdrRepository:
    """iThink NDR (non-delivery report) actions."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def add_action(self, shipments: List[Dict[str, Any]]) -> Dict[str, Any]:
        return await self.http.post(IThinkEndpoints.NDR_ACTION, {"shipments": shipments})
