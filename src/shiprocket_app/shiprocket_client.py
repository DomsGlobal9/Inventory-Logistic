import logging
from typing import Any, Dict, Optional
import httpx
from src.config.shiprocket_config import (
    SHIPROCKET_TIMEOUT_SECONDS,
    SHIPROCKET_CONNECT_TIMEOUT_SECONDS,
    shiprocket_url,
)

logger = logging.getLogger(__name__)


class ShiprocketError(Exception):
    """Base error for Shiprocket calls."""


class ShiprocketUnavailableError(ShiprocketError):
    """Shiprocket could not be reached or returned an unreadable / 5xx response."""


class ShiprocketAPIError(ShiprocketError):
    """Shiprocket answered with a 4xx error."""

    def __init__(self, status_code: int, message: str, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.payload = payload


class ShiprocketHttpClient:
    """Shared async HTTP client for every Shiprocket module."""

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(SHIPROCKET_TIMEOUT_SECONDS, connect=SHIPROCKET_CONNECT_TIMEOUT_SECONDS),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
                headers={
                    "User-Agent": "ScaleezyLogistics/1.0",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        token: Optional[str] = None,
        path_params: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Any] = None,
    ) -> Any:
        url = shiprocket_url(path, **(path_params or {}))
        headers = {"Authorization": f"Bearer {token}"} if token else None
        client = await self._get_client()

        try:
            response = await client.request(method, url, params=params, json=json, headers=headers)
        except httpx.RequestError as exc:
            logger.error("Network error calling Shiprocket %s %s: %s", method, path, exc)
            raise ShiprocketUnavailableError(f"Unable to reach Shiprocket: {exc}") from exc

        try:
            payload = response.json() if response.content else None
        except ValueError:
            payload = None

        if response.status_code >= 500:
            logger.error("Shiprocket %s %s returned HTTP %s", method, path, response.status_code)
            raise ShiprocketUnavailableError(f"Shiprocket returned HTTP {response.status_code}")

        if response.status_code >= 400:
            message = _extract_message(payload) or f"Shiprocket returned HTTP {response.status_code}"
            logger.warning("Shiprocket %s %s returned HTTP %s: %s", method, path, response.status_code, message)
            raise ShiprocketAPIError(response.status_code, message, payload)

        # Some endpoints (e.g. logout: 202 text/html) answer success with plain text.
        if payload is None and response.content:
            return {"message": response.text.strip()}

        return payload


def _extract_message(payload: Any) -> Optional[str]:
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    return None


shiprocket_http = ShiprocketHttpClient()
