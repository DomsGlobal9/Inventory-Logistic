from typing import Any, Dict
from src.config.shiprocket_config import ShiprocketEndpoints
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketAuthService, shiprocket_auth_service


class ShiprocketAccountRepository:
    """Shiprocket wallet, statement and weight-discrepancy endpoints."""

    def __init__(self, auth_service: ShiprocketAuthService = shiprocket_auth_service):
        self.auth_service = auth_service

    async def get_wallet_balance(self) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.WALLET_BALANCE)

    async def get_statement(self, params: Dict[str, Any]) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.ACCOUNT_STATEMENT, params=params)

    async def get_discrepancies(self) -> Any:
        return await self.auth_service.request("GET", ShiprocketEndpoints.BILLING_DISCREPANCY)
