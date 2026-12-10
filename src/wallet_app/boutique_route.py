"""A boutique's wallet, online recharges, and Razorpay's webhook.

/boutiques/{id}/wallet...                what the CRM calls for a boutique: balance, history, recharges.
/inventory/shops/{id}/wallet/recharges   the same online recharges for a shop of Inventory.
/staff/wallets...                        ScaleEzy staff (the admin screen): needs a key from LOGISTICS_MONEY_KEYS.
/razorpay/webhook                        Razorpay itself. Signed with RAZORPAY_WEBHOOK_SECRET, so it needs no API key.
"""
from typing import Annotated, Any, List, Optional
from fastapi import APIRouter, BackgroundTasks, Header, Path, Query, Request, status
from src.inventory_app.services import inventory_service
from src.wallet_app.boutique_schemas import (
    AdjustmentIn, BoutiqueWalletView, CheckReport, EnabledIn, RechargeIn, RechargeStart, RechargeView, StaffWalletList, TransactionView, VerifyIn,
    WebhookAnswer,
)
from src.wallet_app.controller import wallet_controller

ID_PATTERN = r"^[A-Za-z0-9_.:-]+$"
BoutiqueId = Annotated[str, Path(min_length=1, max_length=64, pattern=ID_PATTERN, description="The CRM's ID for the boutique (never changes)")]

router = APIRouter(tags=["Boutique wallets and online recharges"])


@router.get("/boutiques/{boutique_id}/wallet", response_model=BoutiqueWalletView,
            summary="The boutique's wallet: what is available, what is held for bookings")
async def get_wallet(boutique_id: BoutiqueId):
    return await wallet_controller.get(boutique_id)


@router.get("/boutiques/{boutique_id}/wallet/transactions", response_model=List[TransactionView],
            summary="Every movement of the wallet's money, newest first")
async def transactions(boutique_id: BoutiqueId, limit: int = Query(100, ge=1, le=500),
                       before_id: Optional[int] = Query(None, ge=1, description="Older than this transaction")):
    return await wallet_controller.transactions(boutique_id, limit, before_id)


# ---------- Online recharges: the same four calls for a boutique and for a shop ----------

def _recharge_calls(prefix: str, kind: str, owner_id: Any) -> None:
    @router.get(prefix, response_model=List[RechargeView], summary="Online recharges, newest first", name=f"{kind}_online_recharges")
    async def recharges(owner: owner_id):
        return await wallet_controller.recharges((kind, owner))

    @router.post(prefix, response_model=RechargeStart, status_code=status.HTTP_201_CREATED, name=f"{kind}_start_recharge",
                 summary="Start a recharge: a Razorpay order, and what to open Checkout with")
    async def start(owner: owner_id, body: RechargeIn):
        return await wallet_controller.start_recharge((kind, owner), body)

    @router.post(prefix + "/{recharge_id}/verify", response_model=RechargeView, name=f"{kind}_verify_recharge",
                 summary="Checkout's result: checked, then the wallet is credited (once)")
    async def verify(owner: owner_id, recharge_id: int, body: VerifyIn, background: BackgroundTasks):
        done = await wallet_controller.verify_recharge((kind, owner), recharge_id, body)
        background.add_task(inventory_service.booking.book_waiting)  # parcels that waited for this money
        return done

    @router.post(prefix + "/{recharge_id}/sync", response_model=RechargeView, name=f"{kind}_sync_recharge",
                 summary="Ask Razorpay whether a waiting recharge was paid")
    async def sync(owner: owner_id, recharge_id: int, background: BackgroundTasks):
        done = await wallet_controller.sync_recharge((kind, owner), recharge_id)
        background.add_task(inventory_service.booking.book_waiting)
        return done


_recharge_calls("/boutiques/{boutique_id}/wallet/recharges", "boutique",
                Annotated[str, Path(alias="boutique_id", min_length=1, max_length=64, pattern=ID_PATTERN)])
_recharge_calls("/inventory/shops/{client_id}/wallet/recharges", "shop", Annotated[str, Path(alias="client_id", min_length=1, max_length=100)])


@router.post("/razorpay/webhook", response_model=WebhookAnswer, summary="Razorpay's payment, refund and dispute events (signed)")
async def razorpay_webhook(request: Request, background: BackgroundTasks, x_razorpay_signature: str = Header("", alias="X-Razorpay-Signature")):
    done = await wallet_controller.webhook(await request.body(), x_razorpay_signature)
    if done.handled:
        background.add_task(inventory_service.booking.book_waiting)
    return done


# ---------- Staff ----------

@router.get("/staff/wallets", response_model=StaffWalletList, summary="Every boutique's wallet (staff)")
async def staff_wallets():
    return await wallet_controller.staff_list()


@router.get("/staff/wallets/check", response_model=CheckReport,
            summary="Rebuild every wallet from its transactions and report any difference (staff)")
async def check_wallets():
    return await wallet_controller.check()


@router.put("/staff/wallets/{boutique_id}/enabled", response_model=BoutiqueWalletView,
            summary="Charge the boutique's bookings to its wallet, or stop (staff)")
async def set_enabled(boutique_id: BoutiqueId, body: EnabledIn):
    return await wallet_controller.set_enabled(boutique_id, body)


@router.post("/staff/wallets/{boutique_id}/adjustments", response_model=TransactionView, status_code=status.HTTP_201_CREATED,
             summary="Add or take money with a reason, e.g. a courier's extra charge (staff)")
async def adjust(boutique_id: BoutiqueId, body: AdjustmentIn):
    return await wallet_controller.adjust(boutique_id, body)
