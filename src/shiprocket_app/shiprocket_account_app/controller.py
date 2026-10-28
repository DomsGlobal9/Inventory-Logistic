from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_account_app.services import ShiprocketAccountService, shiprocket_account_service
from src.shiprocket_app.shiprocket_account_app.schemas import (
    DiscrepancyResponse,
    StatementQuery,
    StatementResponse,
    WalletBalanceResponse,
)


class ShiprocketAccountController:
    def __init__(self, service: ShiprocketAccountService = shiprocket_account_service):
        self.service = service

    async def get_wallet_balance(self) -> WalletBalanceResponse:
        return WalletBalanceResponse(**await call_shiprocket(self.service.get_wallet_balance()))

    async def get_statement(self, query: StatementQuery) -> StatementResponse:
        return StatementResponse(**await call_shiprocket(self.service.get_statement(query)))

    async def get_discrepancies(self) -> DiscrepancyResponse:
        return DiscrepancyResponse(**await call_shiprocket(self.service.get_discrepancies()))


shiprocket_account_controller = ShiprocketAccountController()
