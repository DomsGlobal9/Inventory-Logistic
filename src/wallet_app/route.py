"""Boutiques' shipping wallets.

/boutiques/{id}/wallet...   what the CRM calls for a boutique: balance, history, recharges.
/staff/wallets...           Scaleezy staff: every wallet, switching charging on, adjustments, the check.
/razorpay/webhook           Razorpay itself. Signed with RAZORPAY_WEBHOOK_SECRET, so it needs no API key.
"""
from typing import List, Optional
from fastapi import APIRouter, Header, Path, Query, Request, status
from src.wallet_app.controller import wallet_controller
from src.wallet_app.schemas import (
    AdjustmentIn, CheckReport, EnabledIn, RechargeIn, RechargeStart, RechargeView, StaffWalletList, TransactionView,
    VerifyIn, WalletView, WebhookAnswer,
)

BOUTIQUE_ID = Path(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$",
                   description="The CRM's ID for the boutique (never changes)")

router = APIRouter(tags=["Boutique wallets"])


@router.get("/boutiques/{boutique_id}/wallet", response_model=WalletView,
            summary="The boutique's wallet: what is available, what is held for bookings")
async def get_wallet(boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.get(boutique_id)


@router.get("/boutiques/{boutique_id}/wallet/transactions", response_model=List[TransactionView],
            summary="Every movement of the wallet's money, newest first")
async def transactions(boutique_id: str = BOUTIQUE_ID, limit: int = Query(100, ge=1, le=500),
                       before_id: Optional[int] = Query(None, ge=1, description="Older than this transaction")):
    return await wallet_controller.transactions(boutique_id, limit, before_id)


@router.get("/boutiques/{boutique_id}/wallet/recharges", response_model=List[RechargeView],
            summary="The boutique's recharges, newest first")
async def recharges(boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.recharges(boutique_id)


@router.post("/boutiques/{boutique_id}/wallet/recharges", response_model=RechargeStart,
             status_code=status.HTTP_201_CREATED,
             summary="Start a recharge: a Razorpay order, and what to open Checkout with")
async def start_recharge(body: RechargeIn, boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.start_recharge(boutique_id, body)


@router.post("/boutiques/{boutique_id}/wallet/recharges/{recharge_id}/verify", response_model=RechargeView,
             summary="Checkout's result: checked, then the wallet is credited (once)")
async def verify_recharge(body: VerifyIn, recharge_id: int, boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.verify_recharge(boutique_id, recharge_id, body)


@router.post("/boutiques/{boutique_id}/wallet/recharges/{recharge_id}/sync", response_model=RechargeView,
             summary="Ask Razorpay whether a waiting recharge was paid")
async def sync_recharge(recharge_id: int, boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.sync_recharge(boutique_id, recharge_id)


@router.get("/staff/wallets", response_model=StaffWalletList, summary="Every boutique's wallet (staff)")
async def staff_wallets():
    return await wallet_controller.staff_list()


@router.get("/staff/wallets/check", response_model=CheckReport,
            summary="Rebuild every wallet from its transactions and report any difference (staff)")
async def check_wallets():
    return await wallet_controller.check()


@router.put("/staff/wallets/{boutique_id}/enabled", response_model=WalletView,
            summary="Charge the boutique's bookings to its wallet, or stop (staff)")
async def set_enabled(body: EnabledIn, boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.set_enabled(boutique_id, body)


@router.post("/staff/wallets/{boutique_id}/adjustments", response_model=TransactionView,
             status_code=status.HTTP_201_CREATED,
             summary="Add or take money with a reason, e.g. a courier's extra charge (staff)")
async def adjust(body: AdjustmentIn, boutique_id: str = BOUTIQUE_ID):
    return await wallet_controller.adjust(boutique_id, body)


@router.post("/razorpay/webhook", response_model=WebhookAnswer, summary="Razorpay's payment events (signed)")
async def razorpay_webhook(request: Request, x_razorpay_signature: str = Header("", alias="X-Razorpay-Signature")):
    return await wallet_controller.webhook(await request.body(), x_razorpay_signature)
