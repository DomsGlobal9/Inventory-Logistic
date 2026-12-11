"""The shipping wallet, as the rest of the service uses it.

Shops pay in advance into our bank; staff confirm the payment and it lands in the shop's wallet.
Booking holds a parcel's price, then charges or releases it. Later charges and refunds follow the
parcel. COD cash is not wallet money: it has its own book (src/wallet_app/cod.py).
"""
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from src.boutique_app.models import boutique_shipments
from src.config.wallet_config import WEIGHT_DISPUTE_DAYS
from src.core.db import get_engine
from src.inventory_app.models import parcels
from src.inventory_app.repository import _row, utcnow
from src.wallet_app import issues, rules
from src.wallet_app.cod import cod_book
from src.wallet_app.ledger import Ledger, Owner, Ref, can_spend, ledger, limit_of, transaction
from src.wallet_app.models import razorpay_recharges, wallet_payins as payins, wallets, weight_charges as weights
from src.wallet_app.money import rupees
from src.wallet_app.rules import WalletError

# What a shop reads on its statement.
ENTRY_WORDS = {
    "recharge": "Recharge", "hold": "Set aside for a parcel", "release": "Set-aside money freed", "charge": "Parcel sent",
    "cancel_refund": "Cancelled before pickup: money back", "lost_refund": "Parcel lost: shipping charge back",
    "refund": "Refund", "return_charge": "Parcel came back: return charge", "weight_charge": "Courier found more weight",
    "weight_refund": "Weight dispute won: money back", "correction": "Correction", "recharge_reversed": "Recharge taken back",
    "moved_out": "Moved to another wallet", "moved_in": "Moved from another wallet", "settlement": "Final settlement",
    "cod_set_off": "Paid from your cash-on-delivery money",
}


def clean_utr(raw: str) -> str:
    """Bank references are compared without spaces, dashes or letter case."""
    utr = re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if not 6 <= len(utr) <= 40:
        raise WalletError(400, "Enter the payment's reference (UTR) number, as your bank app shows it.")
    return utr


async def with_names(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`ref_name`: the number people know a parcel by (DSP-000041), not our long ID. Orders are known by theirs."""
    ids = {r["ref_id"] for r in rows if r.get("ref_kind") == "parcel"}
    names: Dict[str, Optional[str]] = {}
    if ids:
        async with get_engine().connect() as conn:
            for p in await conn.execute(select(parcels.c.parcel_id, parcels.c.dispatch_number, parcels.c.order_number).where(parcels.c.parcel_id.in_(ids))):
                names[p.parcel_id] = p.dispatch_number or p.order_number
    for row in rows:
        row["ref_name"] = names.get(row["ref_id"]) if row.get("ref_kind") == "parcel" else row.get("ref_id")
    return rows


async def _provider_of(ref: Ref) -> Optional[str]:
    """The partner that carries this parcel or shipment."""
    query = (select(parcels.c.provider).where(parcels.c.parcel_id == ref[1]) if ref[0] == "parcel"
             else select(boutique_shipments.c.provider).where(boutique_shipments.c.order_number == ref[1]))
    async with get_engine().connect() as conn:
        return (await conn.execute(query)).scalar()


class WalletService:
    def __init__(self, book: Ledger = ledger):
        self.ledger = book

    # ================= Reading =================

    async def enforced(self, owner: Owner) -> bool:
        """Does this shop pay from its wallet? Its own switch, else the setting for everyone."""
        wallet = await self.ledger.find(owner)
        if wallet and wallet["enforced"] is not None:
            return wallet["enforced"]
        return bool((await rules.current())["enabled"])

    async def wallet(self, wallet_id: int) -> Dict[str, Any]:
        wallet = await self.ledger.get(wallet_id)
        if wallet is None:
            raise WalletError(404, f"No wallet {wallet_id}")
        return wallet

    async def view(self, wallet: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        settings = settings or await rules.current()
        usual = settings["auto_extra_limit_paise"]
        low_line = wallet["low_balance_paise"] if wallet["low_balance_paise"] is not None else settings["low_wallet_paise"]
        in_use = bool(wallet["enforced"] if wallet["enforced"] is not None else settings["enabled"])
        return {"wallet_id": wallet["id"], "name": wallet["name"], "in_use": in_use, "balance_paise": wallet["balance_paise"],
                "held_paise": wallet["held_paise"], "extra_limit_paise": limit_of(wallet, usual),
                "can_spend_paise": can_spend(wallet, usual), "low_line_paise": low_line,
                "low": in_use and wallet["balance_paise"] - wallet["held_paise"] < low_line,
                "min_recharge_paise": settings["min_recharge_paise"]}

    async def statement(self, wallet_id: int, before: Optional[int], limit: int, ref: Optional[Ref] = None) -> Dict[str, Any]:
        rows = await self.ledger.list_entries(wallet_id, before, limit, ref)
        for row in await with_names(rows):
            row["text"] = ENTRY_WORDS.get(row["kind"], row["kind"])
        return {"entries": rows, "next_before": rows[-1]["id"] if len(rows) == limit else None}

    # ================= Recharges =================

    async def request_recharge(self, wallet_id: int, amount: int, utr: str, method: str, by: str,
                               note: Optional[str] = None) -> Dict[str, Any]:
        """The shop says it paid. Nothing is added until staff see the money in the bank."""
        least = (await rules.current())["min_recharge_paise"]
        if amount < least:
            raise WalletError(400, f"The smallest recharge is {rupees(least)}.")
        async with get_engine().begin() as conn:
            return await self._save_recharge(conn, wallet_id, amount, utr, method, by, note)

    async def _save_recharge(self, conn, wallet_id, amount, utr, method, by, note) -> Dict[str, Any]:
        utr, typed = clean_utr(utr), (utr or "").strip().lower()
        if typed.startswith("pay_") or re.fullmatch(r"PAY[A-Z0-9]{14}", utr):  # Razorpay's payment ID, before or after we added it
            raise WalletError(409, f"{utr} is an online payment. It is added by itself once Razorpay confirms it: press Check on the recharge.")
        if await self.ledger.get(wallet_id, conn) is None:
            raise WalletError(404, f"No wallet {wallet_id}")
        twice = WalletError(409, f"The payment {utr} has been entered already. Each payment counts once.")
        live = and_(payins.c.utr == utr, payins.c.state != "REJECTED")
        if (await conn.execute(select(payins.c.id).where(live))).first():
            raise twice
        try:
            done = await conn.execute(payins.insert().values(
                wallet_id=wallet_id, amount_paise=amount, utr=utr, method=method, state="PENDING", note=note,
                requested_by=by, created_at=utcnow()))
        except IntegrityError as exc:
            raise twice from exc
        return await self.recharge(done.inserted_primary_key[0], conn)

    async def recharge(self, recharge_id: int, conn=None) -> Dict[str, Any]:
        async with transaction(conn) as c:
            row = _row((await c.execute(select(payins).where(payins.c.id == recharge_id))).first())
        if row is None:
            raise WalletError(404, f"No recharge {recharge_id}")
        return row

    async def _decide(self, conn, recharge_id: int, came_from: str, to: str, by: str, **values) -> Dict[str, Any]:
        """Move a recharge on, once: the second person to press the button is told."""
        done = await conn.execute(update(payins).where(
            and_(payins.c.id == recharge_id, payins.c.state == came_from)).values(
            state=to, decided_by=by, decided_at=utcnow(), **values))
        row = await self.recharge(recharge_id, conn)
        if not done.rowcount:
            raise WalletError(409, f"This recharge is {row['state'].lower()}"
                                   + (f" (by {row['decided_by']})" if row["decided_by"] else "") + ".")
        return row

    async def confirm_recharge(self, recharge_id: int, by: str, amount: Optional[int] = None) -> Dict[str, Any]:
        """Staff saw the money in the bank. `amount`: what really arrived, when it differs."""
        async with get_engine().begin() as conn:
            return await self._confirm(conn, recharge_id, by, amount)

    async def _confirm(self, conn, recharge_id: int, by: str, amount: Optional[int] = None) -> Dict[str, Any]:
        row = await self._decide(conn, recharge_id, "PENDING", "CONFIRMED", by, **({"amount_paise": amount} if amount else {}))
        await self.ledger.add(row["wallet_id"], "recharge", f"recharge:{row['id']}", row["amount_paise"], by, conn=conn, utr=row["utr"])
        await self._mark_first(conn, row["wallet_id"])
        return row

    async def _mark_first(self, conn, wallet_id: int) -> None:
        """The usual extra limit starts with the first recharge, and stops if the only one is taken back."""
        kept = (await conn.execute(select(payins.c.decided_at).where(and_(
            payins.c.wallet_id == wallet_id, payins.c.state == "CONFIRMED")).order_by(payins.c.id).limit(1))).first()
        await conn.execute(update(wallets).where(wallets.c.id == wallet_id).values(first_recharge_at=kept.decided_at if kept else None))

    async def reject_recharge(self, recharge_id: int, by: str, reason: str) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            return await self._decide(conn, recharge_id, "PENDING", "REJECTED", by, note=reason)

    async def staff_recharge(self, wallet_id: int, amount: int, utr: str, method: str, by: str,
                             note: Optional[str] = None) -> Dict[str, Any]:
        """Staff enter a payment they can see in the bank: entered and confirmed in one go (any amount)."""
        async with get_engine().begin() as conn:
            row = await self._save_recharge(conn, wallet_id, amount, utr, method, by, note)
            return await self._confirm(conn, row["id"], by)

    async def reverse_recharge(self, recharge_id: int, by: str, reason: str) -> Dict[str, Any]:
        """The bank or payment company took the money back: so do we, even below zero."""
        async with get_engine().begin() as conn:
            # An online one may have been refunded in part already: only the rest is taken. Its row is locked
            # first, as online.py does, so a refund told at this moment waits for us (or we for it).
            online = _row((await conn.execute(select(razorpay_recharges).where(
                razorpay_recharges.c.payin_id == recharge_id).with_for_update())).first())
            row = await self._decide(conn, recharge_id, "CONFIRMED", "REVERSED", by)
            left = row["amount_paise"] - (online["taken_back_paise"] if online else 0)
            await self.ledger.add(row["wallet_id"], "recharge_reversed", f"recharge-reversed:{row['id']}", -left, by,
                                  conn=conn, utr=row["utr"], reason=reason)
            if online:
                await conn.execute(update(razorpay_recharges).where(razorpay_recharges.c.id == online["id"]).values(
                    taken_back_paise=row["amount_paise"], updated_at=utcnow()))
            await self._mark_first(conn, row["wallet_id"])
        return row

    # ---------- Online (src/wallet_app/online.py): Razorpay is the proof, so nobody confirms ----------

    async def add_online_payment(self, conn, wallet_id: int, amount: int, payment_id: str, by: Optional[str], note: str) -> Dict[str, Any]:
        now = utcnow()
        done = await conn.execute(payins.insert().values(
            wallet_id=wallet_id, amount_paise=amount, utr=payment_id, method="ONLINE", state="CONFIRMED", note=note, requested_by=by or "online",
            decided_by="Razorpay", decided_at=now, created_at=now))
        payin = await self.recharge(done.inserted_primary_key[0], conn)
        await self.ledger.add(wallet_id, "recharge", f"recharge:{payin['id']}", amount, by or "Razorpay", conn=conn, utr=payment_id, reason=note)
        await self._mark_first(conn, wallet_id)
        return payin

    async def take_back_online(self, conn, payin_id: int, amount: int, key: str, reason: str, everything: bool) -> bool:
        """Razorpay gave (part of) a payment back. False when staff had taken that recharge back already."""
        payin = await self.recharge(payin_id, conn)
        if payin["state"] != "CONFIRMED":
            return False
        await self.ledger.add(payin["wallet_id"], "recharge_reversed", key, -amount, "Razorpay", conn=conn, utr=payin["utr"], reason=reason)
        if everything:
            await conn.execute(update(payins).where(payins.c.id == payin_id).values(state="REVERSED", decided_by="Razorpay", decided_at=utcnow()))
            await self._mark_first(conn, payin["wallet_id"])
        return True

    async def list_recharges(self, state: Optional[str] = None, wallet_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
        query = select(payins)
        if state:
            query = query.where(payins.c.state == state)
        if wallet_id:
            query = query.where(payins.c.wallet_id == wallet_id)
        # Waiting ones oldest first: the shop that has waited longest is served first.
        order = payins.c.id if state == "PENDING" else payins.c.id.desc()
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(query.order_by(order).limit(limit))]

    # ================= Putting things right =================

    async def correct(self, wallet_id: int, amount: int, reason: str, by: str, request_id: str, kind: str = "correction") -> Dict[str, Any]:
        """A second line with a reason and a name; the wrong line stays. `request_id` stops a double click."""
        await self.wallet(wallet_id)
        line, new = await self.ledger.add(wallet_id, kind, f"{kind}:{request_id}", amount, by, reason=reason)
        if not new and (line["wallet_id"], line["amount_paise"]) != (wallet_id, amount):
            raise WalletError(409, "This request number was used for another correction.")
        return line

    async def move(self, from_wallet: int, to_wallet: int, amount: int, reason: str, by: str, request_id: str) -> List[Dict[str, Any]]:
        """Money credited to the wrong shop: taken from one and added to the other, both or neither."""
        if from_wallet == to_wallet:
            raise WalletError(400, "Choose two different wallets.")
        await self.wallet(from_wallet)
        await self.wallet(to_wallet)
        steps = [(from_wallet, "moved_out", -amount), (to_wallet, "moved_in", amount)]
        lines = {}
        async with get_engine().begin() as conn:
            # Always the smaller wallet number first, so two moves at once cannot wait on each other.
            for wallet_id, kind, change in sorted(steps):
                lines[kind], new = await self.ledger.add(wallet_id, kind, f"{kind}:{request_id}", change, by, conn=conn, reason=reason)
                if not new and (lines[kind]["wallet_id"], lines[kind]["amount_paise"]) != (wallet_id, change):
                    raise WalletError(409, "This request number was used for another move.")
        return [lines["moved_out"], lines["moved_in"]]

    async def settle(self, wallet_id: int, reason: str, by: str, request_id: str) -> Dict[str, Any]:
        """A shop that left: bring its wallet to zero. How the money is settled outside is for the CA."""
        there = await self.ledger.entry(f"settlement:{request_id}")
        if there:
            return there
        wallet = await self.wallet(wallet_id)
        if wallet["held_paise"]:
            raise WalletError(409, "Money is still set aside for parcels. Finish or cancel them first.")
        if not wallet["balance_paise"]:
            raise WalletError(409, "This wallet is at zero already.")
        return await self.correct(wallet_id, -wallet["balance_paise"], reason, by, request_id, kind="settlement")

    # ================= What happens to a booked parcel =================

    async def on_status(self, ref: Ref, status: str, before: Optional[str]) -> None:
        """Money that follows a parcel's journey. Called before the new status is saved, and every step
        lands once, so a crash in between only means it runs again."""
        what = f"{ref[0].title()} {ref[1]}"
        if status == "CANCELLED":
            if before in (None, "BOOKED"):
                await self.ledger.refund(ref, "cancel_refund", "Cancelled before pickup", "system")
            else:
                await issues.open_issue("cancelled-after-pickup", f"cancelled-after-pickup:{ref[0]}:{ref[1]}",
                                        f"{what} was cancelled after pickup. Nothing was given back; check what the partner did.")
            await cod_book.withdraw(ref, "Parcel cancelled")
        elif status == "RTO_DELIVERED":
            await self._return_charge(ref)
            await cod_book.withdraw(ref, "Parcel came back")
        elif status == "LOST":
            await self.ledger.refund(ref, "lost_refund", "Parcel lost or damaged", "system")
            await cod_book.withdraw(ref, "Parcel lost")
            await issues.open_issue("claim", f"claim:{ref[0]}:{ref[1]}", f"{what} was lost or damaged: claim the goods from the partner.",
                                    data={"ref_kind": ref[0], "ref_id": ref[1]})

    async def _return_charge(self, ref: Ref) -> None:
        hold = await self.ledger.last_hold(ref)
        if hold and hold["state"] == "CHARGED" and hold["return_paise"] > 0:
            # The balance is not checked: a late charge always lands, even below the extra limit.
            await self.ledger.add(hold["wallet_id"], "return_charge", f"return_charge:{hold['id']}", -hold["return_paise"], "system",
                                  reason="Came back undelivered", ref_kind=ref[0], ref_id=ref[1], hold_id=hold["id"])

    async def _charged(self, ref: Ref) -> Dict[str, Any]:
        hold = await self.ledger.last_hold(ref)
        if hold is None or hold["state"] != "CHARGED":
            raise WalletError(409, "This parcel was not charged to a wallet.")
        return hold

    async def refund(self, ref: Ref, amount: int, reason: str, by: str, request_id: str) -> Dict[str, Any]:
        """The partner gave something back (COD fee, less weight): so do we."""
        await self._charged(ref)
        try:
            return await self.ledger.refund(ref, "refund", reason, by, amount=amount, key=f"refund:{request_id}")
        except ValueError as exc:
            raise WalletError(409, str(exc)) from exc

    # ---------- More weight than packed ----------

    async def weight_charge(self, ref: Ref, cost: int, charged_kg: str, packed_kg: Optional[str], proof_url: str, by: str) -> Dict[str, Any]:
        """The courier billed us for more weight. The shop pays the difference and sees the proof."""
        hold = await self._charged(ref)
        amount = cost + rules.gst_on(cost, 0, await _provider_of(ref), await rules.current())
        now = utcnow()
        try:
            async with get_engine().begin() as conn:
                done = await conn.execute(weights.insert().values(
                    wallet_id=hold["wallet_id"], hold_id=hold["id"], ref_kind=ref[0], ref_id=ref[1], cost_paise=cost,
                    amount_paise=amount, packed_kg=packed_kg, charged_kg=charged_kg, proof_url=proof_url, state="CHARGED",
                    by=by, created_at=now, dispute_until=now + timedelta(days=WEIGHT_DISPUTE_DAYS)))
                await self.ledger.add(hold["wallet_id"], "weight_charge", f"weight_charge:{hold['id']}", -amount, by, conn=conn,
                                      reason=f"Courier weighed {charged_kg} kg" + (f", packed as {packed_kg} kg" if packed_kg else ""),
                                      ref_kind=ref[0], ref_id=ref[1], hold_id=hold["id"])
                return await self._weight(done.inserted_primary_key[0], conn)
        except IntegrityError as exc:
            raise WalletError(409, "The extra weight of this parcel has been charged already.") from exc

    async def _weight(self, weight_id: int, conn) -> Dict[str, Any]:
        row = _row((await conn.execute(select(weights).where(weights.c.id == weight_id))).first())
        if row is None:
            raise WalletError(404, f"No weight charge {weight_id}")
        return row

    async def dispute_weight(self, weight_id: int, wallet_id: int, note: str) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            row = await self._weight(weight_id, conn)
            if row["wallet_id"] != wallet_id:
                raise WalletError(404, f"No weight charge {weight_id}")
            done = await conn.execute(update(weights).where(and_(
                weights.c.id == weight_id, weights.c.state == "CHARGED", weights.c.dispute_until >= utcnow())).values(
                state="DISPUTED", dispute_note=note))
            if not done.rowcount:
                raise WalletError(409, "This charge was disputed already." if row["state"] != "CHARGED" else
                                  f"A weight charge can be disputed for {WEIGHT_DISPUTE_DAYS} days; that time is over.")
            row = await self._weight(weight_id, conn)
        await issues.open_issue("weight-dispute", f"weight:{weight_id}",
                                f"The client disputes the weight of {(await with_names([row]))[0]['ref_name'] or row['ref_id']}: {note}",
                                data={"weight_charge_id": weight_id})
        return row

    async def decide_weight(self, weight_id: int, won: bool, by: str, note: Optional[str] = None) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            done = await conn.execute(update(weights).where(and_(weights.c.id == weight_id, weights.c.state == "DISPUTED")).values(
                state="WON" if won else "LOST", decided_at=utcnow()))
            row = await self._weight(weight_id, conn)
            if not done.rowcount:
                raise WalletError(409, "Only an open dispute can be decided.")
            if won:
                await self.ledger.add(row["wallet_id"], "weight_refund", f"weight_refund:{row['hold_id']}", row["amount_paise"], by,
                                      conn=conn, reason=note, ref_kind=row["ref_kind"], ref_id=row["ref_id"], hold_id=row["hold_id"])
        await issues.close_issue(f"weight:{weight_id}", by, note)
        return row

    async def list_weights(self, wallet_id: Optional[int] = None, state: Optional[str] = None) -> List[Dict[str, Any]]:
        query = select(weights)
        if wallet_id:
            query = query.where(weights.c.wallet_id == wallet_id)
        if state:
            query = query.where(weights.c.state == state)
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(query.order_by(weights.c.id.desc()).limit(200))]
        return await with_names(rows)


wallet_service = WalletService()
