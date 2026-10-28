from typing import Annotated
from fastapi import APIRouter, Query
from src.shiprocket_app.shiprocket_account_app.controller import shiprocket_account_controller
from src.shiprocket_app.shiprocket_account_app.schemas import (
    DiscrepancyResponse,
    StatementQuery,
    StatementResponse,
    WalletBalanceResponse,
)

router = APIRouter(
    prefix="/account",
    tags=["Shiprocket Account"],
)


@router.get("/wallet", response_model=WalletBalanceResponse, summary="Wallet balance")
async def get_wallet_balance():
    return await shiprocket_account_controller.get_wallet_balance()


@router.get("/statement", response_model=StatementResponse, summary="Wallet statement (transactions)")
async def get_statement(query: Annotated[StatementQuery, Query()]):
    return await shiprocket_account_controller.get_statement(query)


@router.get(
    "/discrepancies",
    response_model=DiscrepancyResponse,
    summary="Weight discrepancies",
    description="Shipments the courier weighed heavier than declared; Shiprocket deducts the difference from the wallet.",
)
async def get_discrepancies():
    return await shiprocket_account_controller.get_discrepancies()
