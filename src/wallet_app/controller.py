"""A boutique's wallet and online recharges in the shapes the CRM and the admin screen use (rupees),
read from the one ledger in paise."""
import uuid
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from src.boutique_app.models import boutique_shipments as shipments, boutiques
from src.core.db import get_engine
from src.inventory_app.controller import call
from src.inventory_app.repository import _row, utcnow
from src.wallet_app import rules
from src.wallet_app.boutique_schemas import (
    AdjustmentIn, BoutiqueWalletView, CheckReport, EnabledIn, RechargeIn, RechargeStart, RechargeView, StaffWalletList, StaffWalletView,
    TransactionView, VerifyIn, WebhookAnswer,
)
from src.wallet_app.ledger import Owner, can_spend, ledger, limit_of
from src.wallet_app.models import razorpay_recharges
from src.wallet_app.money import to_paise
from src.wallet_app.online import online_recharges, recharge_state
from src.wallet_app.rules import WalletError
from src.wallet_app.services import ENTRY_WORDS, wallet_service

# The ledger's kinds, as this API calls them. Everything else is an ADJUSTMENT.
KINDS = {"recharge": "RECHARGE", "hold": "HOLD", "charge": "CAPTURE", "release": "RELEASE", "cancel_refund": "REFUND", "lost_refund": "REFUND",
         "refund": "REFUND", "weight_refund": "REFUND"}


def to_rupees(paise: Optional[int]) -> float:
    return round((paise or 0) / 100, 2)


def recharge_view(row: Dict[str, Any]) -> RechargeView:
    plain = {k: v for k, v in row.items() if k in RechargeView.model_fields}
    amounts = {name: None if row[f"{name}_paise"] is None else to_rupees(row[f"{name}_paise"]) for name in ("amount", "fee", "tax", "credited")}
    owner = {"boutique_id" if row["owner_kind"] == "boutique" else "client_id": row["owner_id"]}
    return RechargeView(**plain, **amounts, **owner, taken_back=to_rupees(row["taken_back_paise"]))


class WalletController:
    # ================= A boutique =================

    @staticmethod
    async def _wallet(boutique_id: str) -> Dict[str, Any]:
        async with get_engine().connect() as conn:
            boutique = _row((await conn.execute(select(boutiques).where(boutiques.c.boutique_id == boutique_id))).first())
        if boutique is None:
            raise WalletError(404, "No such boutique: it is registered when it first adds a pickup address")
        return await ledger.wallet_of(("boutique", boutique_id), boutique["name"])

    @staticmethod
    def _view(boutique_id: str, wallet: Optional[Dict[str, Any]], settings: Dict[str, Any]) -> Dict[str, Any]:
        wallet = wallet or {"enforced": None, "balance_paise": 0, "held_paise": 0}
        usual = settings["auto_extra_limit_paise"]
        return {"boutique_id": boutique_id, "enabled": bool(settings["enabled"] if wallet["enforced"] is None else wallet["enforced"]),
                "available": to_rupees(wallet["balance_paise"] - wallet["held_paise"]), "held": to_rupees(wallet["held_paise"]),
                "extra_limit": to_rupees(limit_of(wallet, usual)), "can_spend": to_rupees(can_spend(wallet, usual)),
                "min_recharge": to_rupees(settings["min_recharge_paise"]), **recharge_state()}

    async def get(self, boutique_id: str) -> BoutiqueWalletView:
        async def read():
            return self._view(boutique_id, await self._wallet(boutique_id), await rules.current())
        return BoutiqueWalletView(**await call(read()))

    async def transactions(self, boutique_id: str, limit: int, before_id: Optional[int]) -> List[TransactionView]:
        async def read():
            return await self._views(await ledger.list_entries((await self._wallet(boutique_id))["id"], before_id, limit))
        return await call(read())

    @staticmethod
    async def _views(rows: List[Dict[str, Any]]) -> List[TransactionView]:
        numbers = [r["ref_id"] for r in rows if r["ref_kind"] == "shipment"]
        paid = [r["utr"] for r in rows if r["utr"]]
        async with get_engine().connect() as conn:
            ids = {r.order_number: r.id for r in await conn.execute(select(shipments.c.order_number, shipments.c.id).where(
                shipments.c.order_number.in_(numbers)))}
            online = {r.razorpay_payment_id: r.id for r in await conn.execute(select(
                razorpay_recharges.c.razorpay_payment_id, razorpay_recharges.c.id).where(razorpay_recharges.c.razorpay_payment_id.in_(paid)))}
        views = []
        for r in rows:
            available, held = r["amount_paise"] - r["held_paise"], r["held_paise"]
            number = r["ref_id"] if r["ref_kind"] == "shipment" else None
            views.append(TransactionView(
                id=r["id"], kind=KINDS.get(r["kind"], "ADJUSTMENT"), amount=to_rupees(max(abs(available), abs(held))),
                available_change=to_rupees(available), held_change=to_rupees(held), available_after=to_rupees(r["balance_after"] - r["held_after"]),
                held_after=to_rupees(r["held_after"]), shipment_id=ids.get(number), order_number=number, recharge_id=online.get(r["utr"]),
                note=r["reason"] or ENTRY_WORDS.get(r["kind"]), by=r["by"], created_at=r["created_at"]))
        return views

    # ================= Online recharges, of a shop or a boutique =================

    async def _known(self, owner: Owner) -> None:
        if owner[0] == "boutique":
            await self._wallet(owner[1])

    async def recharges(self, owner: Owner) -> List[RechargeView]:
        async def read():
            await self._known(owner)
            return [recharge_view(r) for r in await online_recharges.list(owner)]
        return await call(read())

    async def start_recharge(self, owner: Owner, body: RechargeIn) -> RechargeStart:
        async def start():
            await self._known(owner)
            started = await online_recharges.start(owner, to_paise(body.amount), body.by)
            return RechargeStart(recharge=recharge_view(started["recharge"]), checkout=started["checkout"])
        return await call(start())

    async def verify_recharge(self, owner: Owner, recharge_id: int, body: VerifyIn) -> RechargeView:
        return recharge_view(await call(online_recharges.verify(owner, recharge_id, body.razorpay_order_id, body.razorpay_payment_id,
                                                                body.razorpay_signature)))

    async def sync_recharge(self, owner: Owner, recharge_id: int) -> RechargeView:
        return recharge_view(await call(online_recharges.sync(owner, recharge_id)))

    async def webhook(self, body: bytes, signature: str) -> WebhookAnswer:
        return WebhookAnswer(**await call(online_recharges.webhook(body, signature)))

    # ================= Staff: every boutique =================

    async def staff_list(self) -> StaffWalletList:
        async def read():
            settings, wallets = await rules.current(), {}
            for wallet in await ledger.all_wallets():
                wallets.update({o["owner_id"]: wallet for o in wallet["owners"] if o["kind"] == "boutique"})
            async with get_engine().connect() as conn:
                rows = [_row(r) for r in await conn.execute(select(boutiques).order_by(boutiques.c.name))]
            views = []
            for row in rows:
                wallet = wallets.get(row["boutique_id"])
                switched = {"enabled_by": wallet["enforced_by"], "enabled_at": wallet["enforced_at"], "updated_at": wallet["updated_at"]} if wallet else {}
                views.append(StaffWalletView(**self._view(row["boutique_id"], wallet, settings), boutique_name=row["name"],
                                             has_wallet=wallet is not None, **switched))
            return StaffWalletList(total=len(views), wallets=views, **recharge_state())
        return await call(read())

    async def set_enabled(self, boutique_id: str, body: EnabledIn) -> BoutiqueWalletView:
        async def change():
            wallet = await self._wallet(boutique_id)
            await ledger.change_wallet(wallet["id"], enforced=body.enabled, enforced_by=body.by.strip(), enforced_at=utcnow())
        await call(change())
        return await self.get(boutique_id)

    async def adjust(self, boutique_id: str, body: AdjustmentIn) -> TransactionView:
        async def change():
            wallet, request_id = await self._wallet(boutique_id), uuid.uuid4().hex
            await wallet_service.correct(wallet["id"], to_paise(body.amount), body.reason.strip(), body.by.strip(), request_id)
            return (await self._views([await ledger.entry(f"correction:{request_id}")]))[0]
        return await call(change())

    async def check(self) -> CheckReport:
        """Every wallet rebuilt from its lines: available and held must match, and held the bookings still open."""
        async def read():
            wallets, problems = await ledger.all_wallets(), []
            who = {w["id"]: (w["owners"][0]["owner_id"] if w["owners"] else f"wallet {w['id']}") for w in wallets}
            for wrong in await ledger.check():
                for what, expected, actual in (
                        ("available vs. transactions", wrong["lines_balance"] - wrong["lines_held"], wrong["balance_paise"] - wrong["held_paise"]),
                        ("held vs. transactions", wrong["lines_held"], wrong["held_paise"]),
                        ("held vs. bookings waiting for a result", wrong["live_holds"], wrong["held_paise"])):
                    if expected != actual:
                        problems.append({"boutique_id": who[wrong["id"]], "what": what, "expected": to_rupees(expected), "actual": to_rupees(actual)})
            return CheckReport(ok=not problems, wallets=len(wallets), problems=problems)
        return await call(read())


wallet_controller = WalletController()
