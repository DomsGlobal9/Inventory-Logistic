from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from src.wallet_app.schemas import (
    AdjustmentIn, CheckReport, EnabledIn, RechargeIn, RechargeStart, RechargeView, StaffWalletList, StaffWalletView,
    TransactionView, VerifyIn, WalletView, WebhookAnswer,
)
from src.wallet_app.services import WalletError, WalletService, to_paise, to_rupees, wallet_service


def wallet_view(row: Dict[str, Any]) -> WalletView:
    return WalletView(boutique_id=row["boutique_id"], enabled=bool(row.get("enabled")),
                      available=to_rupees(row.get("available_paise")), held=to_rupees(row.get("held_paise")),
                      recharge_enabled=row.get("recharge_enabled", False), recharge_mode=row.get("recharge_mode"),
                      recharge_message=row.get("recharge_message"))


def transaction_view(row: Dict[str, Any]) -> TransactionView:
    return TransactionView(
        id=row["id"], kind=row["kind"], amount=to_rupees(row["amount_paise"]),
        available_change=to_rupees(row["available_change_paise"]), held_change=to_rupees(row["held_change_paise"]),
        available_after=to_rupees(row["available_after_paise"]), held_after=to_rupees(row["held_after_paise"]),
        shipment_id=row.get("shipment_id"), order_number=row.get("order_number"), recharge_id=row.get("recharge_id"),
        note=row.get("note"), by=row.get("by"), created_at=row["created_at"])


def recharge_view(row: Dict[str, Any]) -> RechargeView:
    return RechargeView(**{k: v for k, v in row.items() if k in RechargeView.model_fields},
                        amount=to_rupees(row["amount_paise"]),
                        **{name: None if row.get(f"{name}_paise") is None else to_rupees(row[f"{name}_paise"])
                           for name in ("fee", "tax", "credited")})


class WalletController:
    def __init__(self, service: WalletService = wallet_service):
        self.service = service

    @staticmethod
    async def _call(task):
        try:
            return await task
        except WalletError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)

    async def get(self, boutique_id: str) -> WalletView:
        return wallet_view(await self._call(self.service.summary(boutique_id)))

    async def transactions(self, boutique_id: str, limit: int, before_id: Optional[int]) -> List[TransactionView]:
        return [transaction_view(r) for r in await self._call(self.service.transactions(boutique_id, limit, before_id))]

    async def recharges(self, boutique_id: str) -> List[RechargeView]:
        return [recharge_view(r) for r in await self._call(self.service.recharges(boutique_id))]

    async def start_recharge(self, boutique_id: str, body: RechargeIn) -> RechargeStart:
        started = await self._call(self.service.start_recharge(boutique_id, to_paise(body.amount), body.by))
        return RechargeStart(recharge=recharge_view(started["recharge"]), checkout=started["checkout"])

    async def verify_recharge(self, boutique_id: str, recharge_id: int, body: VerifyIn) -> RechargeView:
        return recharge_view(await self._call(self.service.verify_recharge(
            boutique_id, recharge_id, body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature)))

    async def sync_recharge(self, boutique_id: str, recharge_id: int) -> RechargeView:
        return recharge_view(await self._call(self.service.sync_recharge(boutique_id, recharge_id)))

    async def staff_list(self) -> StaffWalletList:
        data = await self._call(self.service.staff_list())
        state = {k: data[k] for k in ("recharge_enabled", "recharge_mode", "recharge_message")}
        wallets = [StaffWalletView(**wallet_view({**row, **state}).model_dump(), boutique_name=row["boutique_name"],
                                   has_wallet=row.get("enabled") is not None, enabled_by=row.get("enabled_by"),
                                   enabled_at=row.get("enabled_at"), updated_at=row.get("updated_at"))
                   for row in data["wallets"]]
        return StaffWalletList(total=len(wallets), wallets=wallets, **state)

    async def set_enabled(self, boutique_id: str, body: EnabledIn) -> WalletView:
        return wallet_view(await self._call(self.service.set_enabled(boutique_id, body.enabled, body.by)))

    async def adjust(self, boutique_id: str, body: AdjustmentIn) -> TransactionView:
        return transaction_view(await self._call(self.service.adjust(boutique_id, to_paise(body.amount),
                                                                     body.reason, body.by)))

    async def check(self) -> CheckReport:
        return CheckReport(**await self._call(self.service.check()))

    async def webhook(self, body: bytes, signature: str) -> WebhookAnswer:
        return WebhookAnswer(**await self._call(self.service.webhook(body, signature)))


wallet_controller = WalletController()
