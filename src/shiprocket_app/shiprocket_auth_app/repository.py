from typing import Any, Dict
from src.shiprocket_app.shiprocket_client import (
    ShiprocketHttpClient,
    ShiprocketUnavailableError,
    shiprocket_http,
)
from src.config.shiprocket_config import ShiprocketEndpoints


class ShiprocketAuthRepository:
    """Shiprocket auth endpoints: login and logout."""

    def __init__(self, http: ShiprocketHttpClient = shiprocket_http):
        self.http = http

    async def login(self, email: str, password: str) -> Dict[str, Any]:
        payload = await self.http.request(
            "POST",
            ShiprocketEndpoints.AUTH_LOGIN,
            json={"email": email, "password": password},
        )
        if not isinstance(payload, dict) or not payload.get("token"):
            raise ShiprocketUnavailableError("Shiprocket login response did not include a token")
        return payload

    async def logout(self, token: str) -> Any:
        return await self.http.request("POST", ShiprocketEndpoints.AUTH_LOGOUT, token=token)
