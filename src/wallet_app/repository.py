"""Database access for wallets (SQLAlchemy Core, Postgres and SQLite).

Every change of money happens inside one database transaction that (1) changes the wallet with a
single UPDATE, guarded where it must be ("only if at least this much is available", "only if this
charge is still HELD"), and (2) writes the matching wallet_transactions row. A guard that matches
nothing changes nothing, which is what makes two bookings at once, or a payment reported by both
Checkout and the webhook, safe: the second one finds nothing to do.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection
from src.boutique_app.models import boutiques
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app.models import (
    boutique_wallets as wallets, wallet_charges as charges, wallet_recharges as recharges,
    wallet_transactions as transactions,
)

# Ledger kinds
RECHARGE = "RECHARGE"
HOLD = "HOLD"
CAPTURE = "CAPTURE"
RELEASE = "RELEASE"
REFUND = "REFUND"
ADJUSTMENT = "ADJUSTMENT"

# Charge statuses
HELD = "HELD"
CAPTURED = "CAPTURED"
RELEASED = "RELEASED"
REFUNDED = "REFUNDED"

# Recharge statuses
CREATED = "CREATED"
PAID = "PAID"
FAILED = "FAILED"


class WalletMissing(Exception):
    """The boutique has no wallet row: nothing was changed (the transaction is rolled back)."""


def _rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def _must(moved: Optional[Dict[str, Any]], boutique_id: str) -> Dict[str, Any]:
    if moved is None:
        raise WalletMissing(boutique_id)
    return moved


class InsufficientBalance(Exception):
    def __init__(self, available_paise: int):
        super().__init__(available_paise)
        self.available_paise = available_paise


async def _apply(conn: AsyncConnection, boutique_id: str, kind: str, amount: int, available_change: int,
                 held_change: int, require_available: Optional[int] = None, **refs: Any) -> Optional[Dict[str, Any]]:
    """Change one wallet and record it. None when the wallet is missing or the guard fails."""
    now = utcnow()
    stmt = update(wallets).where(wallets.c.boutique_id == boutique_id)
    if require_available is not None:
        stmt = stmt.where(wallets.c.available_paise >= require_available)
    result = await conn.execute(stmt.values(available_paise=wallets.c.available_paise + available_change,
                                            held_paise=wallets.c.held_paise + held_change, updated_at=now))
    if result.rowcount != 1:
        return None
    wallet = (await conn.execute(select(wallets).where(wallets.c.boutique_id == boutique_id))).first()
    row = {"boutique_id": boutique_id, "kind": kind, "amount_paise": amount,
           "available_change_paise": available_change, "held_change_paise": held_change,
           "available_after_paise": wallet.available_paise, "held_after_paise": wallet.held_paise,
           "created_at": now, **refs}
    inserted = await conn.execute(transactions.insert().values(**row))
    return {"id": inserted.inserted_primary_key[0], **row}


class WalletRepository:
    # ---------- Boutiques and wallets ----------

    async def get_boutique(self, boutique_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(boutiques).where(boutiques.c.boutique_id == boutique_id))).first())

    async def get_wallet(self, boutique_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(wallets).where(wallets.c.boutique_id == boutique_id))).first())

    async def ensure_wallet(self, boutique_id: str) -> Dict[str, Any]:
        wallet = await self.get_wallet(boutique_id)
        if wallet is not None:
            return wallet
        now = utcnow()
        try:
            async with get_engine().begin() as conn:
                await conn.execute(wallets.insert().values(boutique_id=boutique_id, enabled=False, available_paise=0,
                                                           held_paise=0, created_at=now, updated_at=now))
        except IntegrityError:
            pass  # made at the same moment by another request
        return await self.get_wallet(boutique_id)

    async def list_wallets(self) -> List[Dict[str, Any]]:
        """Every boutique, with its wallet when it has one."""
        query = (select(boutiques.c.boutique_id, boutiques.c.name.label("boutique_name"), wallets.c.enabled,
                        wallets.c.available_paise, wallets.c.held_paise, wallets.c.enabled_by, wallets.c.enabled_at,
                        wallets.c.updated_at)
                 .select_from(boutiques.outerjoin(wallets, wallets.c.boutique_id == boutiques.c.boutique_id))
                 .order_by(boutiques.c.name))
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(query)]

    async def set_enabled(self, boutique_id: str, enabled: bool, by: str) -> Dict[str, Any]:
        now = utcnow()
        async with get_engine().begin() as conn:
            await conn.execute(update(wallets).where(wallets.c.boutique_id == boutique_id)
                               .values(enabled=enabled, enabled_by=by, enabled_at=now, updated_at=now))
        return await self.get_wallet(boutique_id)

    # ---------- Charges for bookings ----------

    async def hold(self, boutique_id: str, amount: int, order_number: str) -> Dict[str, Any]:
        """Set money aside for a booking. InsufficientBalance (nothing changed) when there is not enough."""
        now = utcnow()
        async with get_engine().begin() as conn:
            inserted = await conn.execute(charges.insert().values(
                boutique_id=boutique_id, order_number=order_number, amount_paise=amount, status=HELD,
                created_at=now, updated_at=now))
            charge_id = inserted.inserted_primary_key[0]
            moved = await _apply(conn, boutique_id, HOLD, amount, -amount, amount, require_available=amount,
                                 charge_id=charge_id, order_number=order_number, note=f"Booking {order_number}")
            if moved is None:
                wallet = (await conn.execute(select(wallets.c.available_paise)
                                             .where(wallets.c.boutique_id == boutique_id))).first()
                raise InsufficientBalance(wallet.available_paise if wallet else 0)  # rolls the charge back too
        return await self.get_charge(charge_id)

    async def get_charge(self, charge_id: int) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(charges).where(charges.c.id == charge_id))).first())

    async def charge_for_shipment(self, shipment_id: int) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(charges).where(charges.c.shipment_id == shipment_id))).first())

    async def attach_charge(self, charge_id: int, shipment_id: int) -> None:
        async with get_engine().begin() as conn:
            await conn.execute(update(charges).where(charges.c.id == charge_id)
                               .values(shipment_id=shipment_id, updated_at=utcnow()))
            await conn.execute(update(transactions).where(transactions.c.charge_id == charge_id)
                               .values(shipment_id=shipment_id))

    async def move_charge(self, charge_id: int, from_status: str, to_status: str, kind: str,
                          available_sign: int, held_sign: int, note: str) -> bool:
        """HELD → CAPTURED / RELEASED, CAPTURED → REFUNDED. False when the charge was not in
        `from_status` (already done by someone else): nothing changes then."""
        async with get_engine().begin() as conn:
            result = await conn.execute(update(charges)
                                        .where(and_(charges.c.id == charge_id, charges.c.status == from_status))
                                        .values(status=to_status, updated_at=utcnow()))
            if result.rowcount != 1:
                return False
            charge = (await conn.execute(select(charges).where(charges.c.id == charge_id))).first()
            amount = charge.amount_paise
            _must(await _apply(conn, charge.boutique_id, kind, amount, available_sign * amount, held_sign * amount,
                               charge_id=charge_id, shipment_id=charge.shipment_id, order_number=charge.order_number,
                               note=note), charge.boutique_id)
        return True

    # ---------- Staff adjustments ----------

    async def adjust(self, boutique_id: str, amount: int, note: str, by: str) -> Dict[str, Any]:
        """Add (amount > 0) or take (amount < 0) money; may go below zero."""
        async with get_engine().begin() as conn:
            return _must(await _apply(conn, boutique_id, ADJUSTMENT, abs(amount), amount, 0, note=note, by=by),
                         boutique_id)

    # ---------- Ledger ----------

    async def list_transactions(self, boutique_id: str, limit: int = 100,
                                before_id: Optional[int] = None) -> List[Dict[str, Any]]:
        query = select(transactions).where(transactions.c.boutique_id == boutique_id)
        if before_id:
            query = query.where(transactions.c.id < before_id)
        async with get_engine().connect() as conn:
            rows = await conn.execute(query.order_by(transactions.c.id.desc()).limit(limit))
            return [_row(r) for r in rows]

    async def ledger_totals(self) -> Dict[str, Dict[str, int]]:
        """What every wallet should hold, rebuilt from its transactions and its open charges."""
        totals: Dict[str, Dict[str, int]] = {}
        async with get_engine().connect() as conn:
            for r in await conn.execute(select(transactions.c.boutique_id,
                                               func.coalesce(func.sum(transactions.c.available_change_paise), 0),
                                               func.coalesce(func.sum(transactions.c.held_change_paise), 0))
                                        .group_by(transactions.c.boutique_id)):
                totals.setdefault(r[0], {})["ledger_available"] = int(r[1])
                totals[r[0]]["ledger_held"] = int(r[2])
            for r in await conn.execute(select(charges.c.boutique_id, func.coalesce(func.sum(charges.c.amount_paise), 0))
                                        .where(charges.c.status == HELD).group_by(charges.c.boutique_id)):
                totals.setdefault(r[0], {})["open_charges"] = int(r[1])
            for r in await conn.execute(select(wallets)):
                entry = totals.setdefault(r.boutique_id, {})
                entry["available"], entry["held"] = int(r.available_paise), int(r.held_paise)
        return totals

    # ---------- Recharges ----------

    async def create_recharge(self, values: Dict[str, Any]) -> Dict[str, Any]:
        now = utcnow()
        async with get_engine().begin() as conn:
            result = await conn.execute(recharges.insert().values(created_at=now, updated_at=now, **values))
            recharge_id = result.inserted_primary_key[0]
        return await self.get_recharge(recharge_id)

    async def update_recharge(self, recharge_id: int, values: Dict[str, Any]) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            await conn.execute(update(recharges).where(recharges.c.id == recharge_id)
                               .values(updated_at=utcnow(), **values))
        return await self.get_recharge(recharge_id)

    async def note_recharge(self, recharge_id: int, message: str) -> Dict[str, Any]:
        """A message on a recharge still waiting for payment (never on one already credited)."""
        async with get_engine().begin() as conn:
            await conn.execute(update(recharges).where(and_(recharges.c.id == recharge_id, recharges.c.status != PAID))
                               .values(message=message, updated_at=utcnow()))
        return await self.get_recharge(recharge_id)

    async def get_recharge(self, recharge_id: int) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(recharges).where(recharges.c.id == recharge_id))).first())

    async def recharge_by_order(self, razorpay_order_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(recharges)
                                            .where(recharges.c.razorpay_order_id == razorpay_order_id))).first())

    async def list_recharges(self, boutique_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(recharges).where(recharges.c.boutique_id == boutique_id)
                                      .order_by(recharges.c.id.desc()).limit(limit))
            return [_row(r) for r in rows]

    async def waiting_recharges(self, created_after: datetime, created_before: datetime) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(recharges).where(and_(
                recharges.c.status == CREATED, recharges.c.razorpay_order_id.is_not(None),
                recharges.c.created_at >= created_after, recharges.c.created_at <= created_before)))
            return [_row(r) for r in rows]

    async def credit_recharge(self, recharge_id: int, payment_id: str, via: str, fee_paise: Optional[int] = None,
                              tax_paise: Optional[int] = None, message: Optional[str] = None) -> bool:
        """Mark a recharge PAID and add what reached us to the wallet, once: the amount paid less
        Razorpay's fee (GST included). False when it was credited already (by Checkout, the
        webhook or the background check, whichever came first). fee_paise None = Razorpay did not
        say, and the whole amount is added."""
        now = utcnow()
        try:
            async with get_engine().begin() as conn:
                recharge = (await conn.execute(select(recharges).where(recharges.c.id == recharge_id))).first()
                if recharge is None:
                    return False
                fee = min(max(int(fee_paise or 0), 0), recharge.amount_paise)
                credited = recharge.amount_paise - fee
                result = await conn.execute(
                    update(recharges).where(and_(recharges.c.id == recharge_id, recharges.c.status != PAID))
                    .values(status=PAID, razorpay_payment_id=payment_id, credited_via=via, paid_at=now,
                            fee_paise=None if fee_paise is None else fee, tax_paise=tax_paise,
                            credited_paise=credited, message=message, updated_at=now))
                if result.rowcount != 1:
                    return False
                note = f"Recharge {recharge.id} (Razorpay {recharge.mode} payment {payment_id})"
                if fee:
                    note += (f": paid {_rupees(recharge.amount_paise)}, Razorpay fee {_rupees(fee)}"
                             + (f" incl. GST {_rupees(tax_paise)}" if tax_paise else ""))
                _must(await _apply(conn, recharge.boutique_id, RECHARGE, credited, credited, 0, recharge_id=recharge_id,
                                   razorpay_payment_id=payment_id, note=note),
                      recharge.boutique_id)
        except IntegrityError:
            return False  # this payment was credited already
        return True
