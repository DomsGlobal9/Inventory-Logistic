from typing import Any, Dict, Optional
from src.config.ithink_config import IThinkEndpoints
from src.ithink_app.ithink_client import IThinkHttpClient, ithink_http

PATHS = {"label": IThinkEndpoints.LABEL, "manifest": IThinkEndpoints.MANIFEST, "invoice": IThinkEndpoints.INVOICE}


class IThinkShippingRepository:
    """iThink shipping documents: label, manifest and invoice PDFs."""

    def __init__(self, http: Optional[IThinkHttpClient] = None):
        self.http = http or ithink_http

    async def get_document(self, document: str, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.http.post(PATHS[document], data)
