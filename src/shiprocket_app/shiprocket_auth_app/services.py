import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from src.config.env_config import settings
from src.config.shiprocket_config import SHIPROCKET_REFUSED_LOGIN_WAIT_SECONDS
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError
from src.shiprocket_app.shiprocket_auth_app.models import ShiprocketToken
from src.shiprocket_app.shiprocket_auth_app.repository import ShiprocketAuthRepository

logger = logging.getLogger(__name__)


class ShiprocketCredentialsError(Exception):
    """USEREMAIL / USERPASSWORD are missing from .env."""


class ShiprocketAuthService:
    """Logs in to Shiprocket and caches the token. Other modules call get_token()."""

    def __init__(self, repository: Optional[ShiprocketAuthRepository] = None):
        self.repository = repository or ShiprocketAuthRepository()
        self._token: Optional[ShiprocketToken] = None
        self._lock = asyncio.Lock()
        self._refused: Optional[ShiprocketAPIError] = None  # Shiprocket's last no to our email and password
        self._refused_until: Optional[datetime] = None

    def _credentials(self) -> tuple:
        email = (settings.USEREMAIL or "").strip()
        password = settings.USERPASSWORD.get_secret_value()
        if not email or not password:
            raise ShiprocketCredentialsError(
                "Shiprocket credentials are not configured. Set USEREMAIL and USERPASSWORD in .env."
            )
        return email, password

    async def _login(self) -> ShiprocketToken:
        email, password = self._credentials()
        try:
            payload = await self.repository.login(email, password)
        except ShiprocketAPIError as exc:
            if exc.status_code in (400, 401, 403):
                self._refused = exc
                self._refused_until = datetime.now(timezone.utc) + timedelta(seconds=SHIPROCKET_REFUSED_LOGIN_WAIT_SECONDS)
                logger.error("Shiprocket refused our login (%s). Check USEREMAIL and USERPASSWORD: they must be a Shiprocket "
                             "API user. Not trying again for %d hours.", exc.message, SHIPROCKET_REFUSED_LOGIN_WAIT_SECONDS // 3600)
            raise
        self._refused = self._refused_until = None
        company_id = payload.get("company_id")
        self._token = ShiprocketToken(
            token=payload["token"],
            email=payload.get("email") or email,
            company_id=str(company_id) if company_id is not None else None,
            issued_at=datetime.now(timezone.utc),
        )
        logger.info("Logged in to Shiprocket; token valid until %s", self._token.expires_at.isoformat())
        return self._token

    async def get_token(self, force_refresh: bool = False) -> str:
        """Return a usable token, logging in when none is cached or it is close to expiry.
        After a refused login the same refusal is given again without asking Shiprocket, until the wait
        is over or a person logs in (`force_refresh`)."""
        if not force_refresh and self._token and self._token.is_usable():
            return self._token.token

        async with self._lock:
            if not force_refresh and self._token and self._token.is_usable():
                return self._token.token
            if not force_refresh and self._refused and datetime.now(timezone.utc) < self._refused_until:
                raise ShiprocketAPIError(self._refused.status_code, self._refused.message, self._refused.payload)
            return (await self._login()).token

    def invalidate(self) -> None:
        """Drop the cached token (e.g. after Shiprocket rejects it with 401)."""
        self._token = None

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call a Shiprocket endpoint with the cached token; on 401 log in again and retry once.

        Every shiprocket_<topic>_app repository should use this instead of calling the HTTP client directly.
        """
        token = await self.get_token()
        try:
            return await self.repository.http.request(method, path, token=token, **kwargs)
        except ShiprocketAPIError as exc:
            if exc.status_code != 401:
                raise
            logger.info("Shiprocket rejected the cached token for %s %s; logging in again", method, path)
            if self._token and self._token.token == token:
                self._token = None
            token = await self.get_token()
            return await self.repository.http.request(method, path, token=token, **kwargs)

    def status(self) -> dict:
        token = self._token
        if token is None:
            return {"authenticated": False, "message": "No active Shiprocket session"}
        return {
            "authenticated": token.is_usable(),
            "email": token.email,
            "company_id": token.company_id,
            "issued_at": token.issued_at,
            "expires_at": token.expires_at,
            "refresh_after": token.refresh_after,
            "message": "Shiprocket session active" if token.is_usable() else "Shiprocket token is due for refresh",
        }

    async def login(self) -> dict:
        await self.get_token(force_refresh=True)
        result = self.status()
        result["message"] = "Logged in to Shiprocket successfully"
        return result

    async def logout(self) -> dict:
        async with self._lock:
            token = self._token
            if token is None:
                return {"logged_out": False, "message": "No active Shiprocket session"}
            try:
                await self.repository.logout(token.token)
            except ShiprocketAPIError as exc:
                if exc.status_code != 401:
                    raise
                logger.info("Shiprocket token was already invalid at logout")
            finally:
                self._token = None
        return {"logged_out": True, "message": "Logged out from Shiprocket successfully"}


shiprocket_auth_service = ShiprocketAuthService()
