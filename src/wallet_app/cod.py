"""Cash on delivery, per shop: expected, received from the partner, paid out to the shop.

The partners pay it into OUR bank, but it belongs to the shops. So it is never wallet money: it has
its own book, and a shop is paid only what the partner has paid us. The one bridge is a set-off:
with the shop's agreement, what its wallet owes us is taken from its payout.
"""
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app import issues
from src.wallet_app.ledger import Owner, Ref, ledger, transaction
from src.wallet_app.models import cod_entries as cod
from src.wallet_app.money import rupees
from src.wallet_app.rules import WalletError

PER_PARCEL = ("EXPECTED", "WITHDRAWN", "RECEIVED")


class CodBook:
    async def _add(self, conn, wallet_id: int, kind: str, amount: int, key: str, by: str, ref: Optional[Ref] = None, **details) -> bool:
        """One line, once per key. False when it was there already."""
        if (await conn.execute(select(cod.c.id).where(cod.c.key == key))).first():
            return False
        await conn.execute(cod.insert().values(
            wallet_id=wallet_id, kind=kind, amount_paise=amount, key=key, by=by, created_at=utcnow(),
            ref_kind=ref[0] if ref else None, ref_id=ref[1] if ref else None, **details))
        return True

    async def expect(self, owner: Owner, ref: Ref, amount: int) -> None:
        """A COD parcel is booked: this much should come back to us."""
        if amount <= 0:
            return
        wallet = await ledger.wallet_of(owner)
        async with get_engine().begin() as conn:
            await self._add(conn, wallet["id"], "EXPECTED", amount, f"expected:{ref[0]}:{ref[1]}", "booking", ref)

    async def of_parcel(self, ref: Ref, conn=None) -> Dict[str, Any]:
        async with transaction(conn) as c:
            rows = [_row(r) for r in await c.execute(select(cod).where(and_(cod.c.ref_kind == ref[0], cod.c.ref_id == ref[1])))]
        return {"wallet_id": rows[0]["wallet_id"] if rows else None,
                **{kind: sum(r["amount_paise"] for r in rows if r["kind"] == kind) for kind in PER_PARCEL}}

    async def withdraw(self, ref: Ref, why: str, by: str = "system") -> None:
        """The cash will not be collected after all."""
        async with get_engine().begin() as conn:
            now = await self.of_parcel(ref, conn)
            left = now["EXPECTED"] - now["WITHDRAWN"] - now["RECEIVED"]
            if now["wallet_id"] and left > 0:
                await self._add(conn, now["wallet_id"], "WITHDRAWN", left, f"withdrawn:{ref[0]}:{ref[1]}", by, ref, note=why)

    async def receive(self, owner: Owner, ref: Ref, amount: int, by: str, note: Optional[str] = None) -> bool:
        """The partner paid us this parcel's cash. Counted once; another amount than expected goes to staff."""
        wallet = await ledger.wallet_of(owner)
        try:
            async with get_engine().begin() as conn:
                now = await self.of_parcel(ref, conn)
                new = await self._add(conn, wallet["id"], "RECEIVED", amount, f"received:{ref[0]}:{ref[1]}", by, ref, note=note)
        except IntegrityError:
            return False
        due = now["EXPECTED"] - now["WITHDRAWN"]
        if new and due != amount:
            await issues.open_issue("cod-differs", f"cod-differs:{ref[0]}:{ref[1]}",
                                    f"{ref[0].title()} {ref[1]}: the partner paid {rupees(amount)}, but {rupees(due)} was to be collected.")
        return new

    async def claim_paid(self, owner: Owner, ref: Ref, amount: int, by: str, note: Optional[str] = None) -> bool:
        """The partner paid for lost goods: that money is the shop's, and goes out with its COD money."""
        wallet = await ledger.wallet_of(owner)
        async with get_engine().begin() as conn:
            new = await self._add(conn, wallet["id"], "CLAIM", amount, f"claim:{ref[0]}:{ref[1]}", by, ref, note=note)
        if new:
            await issues.close_issue(f"claim:{ref[0]}:{ref[1]}", by, f"Paid {rupees(amount)}")
        return new

    async def totals(self, wallet_id: int, conn=None) -> Dict[str, int]:
        async with transaction(conn) as c:
            rows = await c.execute(select(cod.c.kind, func.sum(cod.c.amount_paise)).where(cod.c.wallet_id == wallet_id).group_by(cod.c.kind))
            total = {kind: int(amount) for kind, amount in rows}
            still_open = await self._open(c, wallet_id)
        received, claims, paid, set_off = (total.get(k, 0) for k in ("RECEIVED", "CLAIM", "PAID_OUT", "SET_OFF"))
        return {"expected_paise": sum(e["amount_paise"] for e in still_open), "received_paise": received, "claims_paise": claims,
                "paid_out_paise": paid, "set_off_paise": set_off, "to_pay_paise": received + claims - paid - set_off}

    async def _open(self, conn, wallet_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Parcels whose cash has not come back yet. Counted per parcel, so one paid more than
        expected cannot hide another that was never paid."""
        query = select(cod).where(cod.c.kind.in_(PER_PARCEL))
        if wallet_id is not None:
            query = query.where(cod.c.wallet_id == wallet_id)
        left: Dict[Ref, Dict[str, Any]] = {}
        for row in [_row(r) for r in await conn.execute(query)]:
            entry = left.setdefault((row["ref_kind"], row["ref_id"]), {
                "wallet_id": row["wallet_id"], "ref_kind": row["ref_kind"], "ref_id": row["ref_id"], "amount_paise": 0, "received": False})
            entry["amount_paise"] += row["amount_paise"] if row["kind"] == "EXPECTED" else -row["amount_paise"]
            entry["received"] = entry["received"] or row["kind"] == "RECEIVED"
        return [e for e in left.values() if e["amount_paise"] > 0 and not e.pop("received")]

    async def open_parcels(self, wallet_id: Optional[int] = None) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return await self._open(conn, wallet_id)

    async def pay_out(self, wallet_id: int, amount: int, bank_ref: str, by: str, set_off: int = 0,
                      note: Optional[str] = None) -> Dict[str, int]:
        """Staff sent the shop its money. `set_off`: this much of it paid the shop's own wallet debt instead."""
        if amount < 0 or set_off < 0 or amount + set_off <= 0:
            raise WalletError(400, "Enter an amount to pay.")
        twice = WalletError(409, f"The bank transfer {bank_ref} has been entered already.")
        try:
            async with get_engine().begin() as conn:
                # Locked, so two payouts at once cannot both use the same money.
                wallet = await ledger.get(wallet_id, conn, lock=True)
                if wallet is None:
                    raise WalletError(404, f"No wallet {wallet_id}")
                if (await conn.execute(select(cod.c.id).where(cod.c.bank_ref == bank_ref))).first():
                    raise twice
                have = (await self.totals(wallet_id, conn))["to_pay_paise"]
                if amount + set_off > have:
                    raise WalletError(409, f"Only {rupees(have)} of this shop's money has reached us and is not paid out yet.")
                if set_off:
                    if not wallet["cod_set_off_agreed_at"]:
                        raise WalletError(409, "The shop has not agreed to pay its shipping from its COD money.")
                    owed = max(-wallet["balance_paise"], 0)
                    if set_off > owed:  # only a debt: COD money must never become wallet credit
                        raise WalletError(409, f"The wallet owes {rupees(owed)}. Only a debt can be set off.")
                    await self._add(conn, wallet_id, "SET_OFF", set_off, f"set-off:{bank_ref}", by, note=note, bank_ref=bank_ref)
                    await ledger.add(wallet_id, "cod_set_off", f"cod_set_off:{bank_ref}", set_off, by, conn=conn, utr=bank_ref, reason=note)
                if amount:
                    await self._add(conn, wallet_id, "PAID_OUT", amount, f"paid:{bank_ref}", by, note=note, bank_ref=bank_ref)
                return await self.totals(wallet_id, conn)
        except IntegrityError as exc:
            raise twice from exc

    async def list_entries(self, wallet_id: int, before: Optional[int] = None, limit: int = 50) -> List[Dict[str, Any]]:
        query = select(cod).where(cod.c.wallet_id == wallet_id)
        if before:
            query = query.where(cod.c.id < before)
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(query.order_by(cod.c.id.desc()).limit(limit))]


cod_book = CodBook()
