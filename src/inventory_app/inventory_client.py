"""Calls to ScaleEzy Inventory, each with a signed service token (RS256 JWT).

Inventory serves many shops and two shops can share a SKU, so every call names the shop
(`clientId`) in its path. Answers come in an envelope: {"success": true, "data": ...} or
{"success": false, "message": "..."}; `request()` returns `data` or raises.
"""
import logging
import time
import uuid
from typing import Any, Dict, Optional
from urllib.parse import quote
import httpx
import jwt
from src.config.env_config import settings
from src.config.inventory_config import (
    INVENTORY_BASE_URL,
    INVENTORY_CONNECT_TIMEOUT_SECONDS,
    INVENTORY_JWT_REFRESH_MARGIN_SECONDS,
    INVENTORY_JWT_SCOPE,
    INVENTORY_JWT_TTL_SECONDS,
    INVENTORY_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class InventoryError(Exception):
    """Base error for Inventory calls."""

    message: str = ""


class InventoryConfigError(InventoryError):
    """Our side is not set up to call Inventory (no private key or key id in .env)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InventoryUnavailableError(InventoryError):
    """Inventory could not be reached, timed out, or answered 5xx / unreadable."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InventoryAPIError(InventoryError):
    """Inventory answered with a 4xx refusal."""

    def __init__(self, status_code: int, message: str, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.payload = payload


def _private_key() -> str:
    # .env holds the PEM on one line with literal \n (works the same locally and on Render).
    return settings.INVENTORY_JWT_PRIVATE_KEY.get_secret_value().replace("\\n", "\n").strip()


def path_part(value: str) -> str:
    """A clientId / SKU / parcel id as one path segment ("SAR/01" must not become two)."""
    return quote(str(value), safe="")


class InventoryTokenSigner:
    """Mints short-lived RS256 tokens and reuses one until shortly before it expires."""

    def __init__(self, private_key: Optional[str] = None, key_id: Optional[str] = None):
        self._private_key = private_key
        self._key_id = key_id
        self._cache: Dict[Optional[str], tuple] = {}

    @property
    def private_key(self) -> str:
        return self._private_key if self._private_key is not None else _private_key()

    @property
    def key_id(self) -> str:
        return self._key_id if self._key_id is not None else settings.INVENTORY_JWT_KEY_ID

    def token(self, client_id: Optional[str] = None) -> str:
        """A token for one shop (`clientId` claim) or, with None, for any shop."""
        now = int(time.time())
        cached = self._cache.get(client_id)
        if cached and cached[1] - INVENTORY_JWT_REFRESH_MARGIN_SECONDS > now:
            return cached[0]
        if not self.private_key or not self.key_id:
            raise InventoryConfigError(
                "Inventory is not set up: INVENTORY_JWT_PRIVATE_KEY and INVENTORY_JWT_KEY_ID are needed in .env")
        expires = now + INVENTORY_JWT_TTL_SECONDS
        claims = {
            "iss": settings.INVENTORY_JWT_ISSUER,
            "aud": settings.INVENTORY_JWT_AUDIENCE,
            "sub": settings.INVENTORY_JWT_SUBJECT,
            "scope": INVENTORY_JWT_SCOPE,
            "iat": now,
            "exp": expires,
            "jti": uuid.uuid4().hex,
        }
        if client_id:
            claims["clientId"] = client_id
        try:
            token = jwt.encode(claims, self.private_key, algorithm="RS256", headers={"kid": self.key_id})
        except (ValueError, TypeError, jwt.PyJWTError) as exc:
            raise InventoryConfigError(f"INVENTORY_JWT_PRIVATE_KEY is not a usable RSA private key: {exc}") from exc
        self._cache[client_id] = (token, expires)
        return token


class InventoryHttpClient:
    """Shared async HTTP client for every call to Inventory."""

    def __init__(self, signer: Optional[InventoryTokenSigner] = None, base_url: str = INVENTORY_BASE_URL,
                 transport: Optional[httpx.AsyncBaseTransport] = None):
        self.signer = signer or InventoryTokenSigner()
        self.base_url = base_url.rstrip("/")
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(INVENTORY_TIMEOUT_SECONDS, connect=INVENTORY_CONNECT_TIMEOUT_SECONDS),
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
                headers={"User-Agent": "ScaleezyLogistics/1.0", "Accept": "application/json"},
                transport=self._transport,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def request(self, method: str, path: str, *, client_id: str, params: Optional[Dict[str, Any]] = None,
                      json: Optional[Any] = None) -> Any:
        """Call Inventory for one shop and return the envelope's `data`."""
        token = self.signer.token(client_id)
        client = await self._get_client()
        try:
            response = await client.request(method, f"{self.base_url}{path}", params=params, json=json,
                                            headers={"Authorization": f"Bearer {token}"})
        except httpx.TimeoutException as exc:
            raise InventoryUnavailableError(f"Inventory did not answer within {INVENTORY_TIMEOUT_SECONDS:g} s") from exc
        except httpx.RequestError as exc:
            logger.error("Network error calling Inventory %s %s: %s", method, path, exc)
            raise InventoryUnavailableError(f"Unable to reach Inventory: {exc}") from exc

        try:
            payload = response.json() if response.content else None
        except ValueError:
            payload = None
        message = payload.get("message") if isinstance(payload, dict) else None

        if response.status_code >= 500:
            logger.error("Inventory %s %s returned HTTP %s", method, path, response.status_code)
            raise InventoryUnavailableError(message or f"Inventory returned HTTP {response.status_code}")
        if response.status_code >= 400:
            raise InventoryAPIError(response.status_code, message or f"Inventory refused the request (HTTP {response.status_code})", payload)
        if not isinstance(payload, dict):
            # A 2xx with no envelope (e.g. the shop switch answering 200 with no body) is still a yes.
            return None
        if payload.get("success") is False:
            raise InventoryAPIError(response.status_code, message or "Inventory refused the request", payload)
        return payload.get("data")


inventory_http = InventoryHttpClient()
