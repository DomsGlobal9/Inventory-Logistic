import logging
from typing import Any, Dict, Optional
import httpx
from src.config.env_config import settings
from src.config.ithink_config import ITHINK_BASE_URL, ITHINK_CONNECT_TIMEOUT_SECONDS, ITHINK_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


class IThinkError(Exception):
    """Base error for iThink Logistics calls."""


class IThinkCredentialsError(IThinkError):
    """ITHINK_ACCESS_TOKEN / ITHINK_SECRET_KEY are missing from .env."""


class IThinkUnavailableError(IThinkError):
    """iThink could not be reached or returned an unreadable / 5xx response."""


class IThinkAPIError(IThinkError):
    """iThink answered with an error (HTTP 4xx or "status": "error" in the body)."""

    def __init__(self, status_code: int, message: str, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.payload = payload


class IThinkHttpClient:
    """Shared async client. Every iThink call is POST {"data": {...credentials, ...payload}}."""

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(ITHINK_TIMEOUT_SECONDS, connect=ITHINK_CONNECT_TIMEOUT_SECONDS),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
                headers={"User-Agent": "ScaleezyLogistics/1.0", "Content-Type": "application/json"},
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    @staticmethod
    def _credentials() -> Dict[str, str]:
        token = settings.ITHINK_ACCESS_TOKEN.get_secret_value()
        secret = settings.ITHINK_SECRET_KEY.get_secret_value()
        if not token or not secret:
            raise IThinkCredentialsError("iThink credentials are not configured. Set ITHINK_ACCESS_TOKEN and ITHINK_SECRET_KEY in .env.")
        return {"access_token": token, "secret_key": secret}

    async def post(self, path: str, data: Dict[str, Any], base_url: str = ITHINK_BASE_URL) -> Dict[str, Any]:
        body = {"data": {**data, **self._credentials()}}
        client = await self._get_client()
        try:
            response = await client.post(f"{base_url}{path}", json=body)
        except httpx.RequestError as exc:
            logger.error("Network error calling iThink %s: %s", path, exc)
            raise IThinkUnavailableError(f"Unable to reach iThink Logistics: {exc}") from exc

        try:
            payload = response.json()
        except ValueError:
            raise IThinkUnavailableError(f"iThink Logistics returned HTTP {response.status_code} without JSON") from None

        if response.status_code >= 500:
            logger.error("iThink %s returned HTTP %s", path, response.status_code)
            raise IThinkUnavailableError(f"iThink Logistics returned HTTP {response.status_code}")

        # Some endpoints answer a bare `null` / `[]` when nothing matches (e.g. order details for a date range).
        if not isinstance(payload, dict):
            return {"status": "success", "data": payload}

        # iThink can report errors with HTTP 200 and "status": "error" in the body; the text is in html_message, message or data.
        if response.status_code >= 400 or str(payload.get("status", "")).lower() == "error":
            text = payload.get("html_message") or payload.get("message") or (payload.get("data") if isinstance(payload.get("data"), str) else None)
            message = str(text or f"iThink returned HTTP {response.status_code}").strip()
            status = int(payload.get("status_code") or response.status_code or 400)
            logger.warning("iThink %s error %s: %s", path, status, message)
            raise IThinkAPIError(status if status >= 400 else 400, message, payload)

        return payload


ithink_http = IThinkHttpClient()
