"""The book itself: every movement of wallet money goes through `_move`, and nowhere else.

One movement = the wallet's totals changed and one line added, in the same database transaction.
Whether there is enough money is decided by the UPDATE's own WHERE, so two parcels packed at the
same second cannot both take the last rupee. Each line has a unique key, so the same thing landing
twice (a retry, a double click, two servers) changes nothing the second time.

What a wallet can spend = balance - held + extra limit.
"""
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, case, func, literal, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app.models import (
    razorpay_recharges, wallet_entries as entries, wallet_holds as holds, wallet_owners as owners, wallet_payins as payins, wallets,
)

Owner = Tuple[str, str]  # ("shop", clientId) or ("boutique", boutique_id)
Ref = Tuple[str, str]    # ("parcel", parcel_id) or ("shipment", our order number)


class NotEnoughMoney(Exception):
    def __init__(self, price: int, can_spend: int):
        super().__init__(f"{price} paise needed, {can_spend} can be spent")
        self.price, self.can_spend = price, can_spend
        self.short_by = price - can_spend


@asynccontextmanager
async def transaction(conn: Optional[AsyncConnection] = None):
    """The caller's transaction when it has one, so several steps land together; else our own."""
    if conn is not None:
        yield conn
        return
    async with get_engine().begin() as own:
        yield own


def _limit(auto_limit: int):
    """The extra limit, as SQL: the wallet's own, else 0 before the first recharge and the usual one after."""
    return func.coalesce(wallets.c.extra_limit_paise, case((wallets.c.first_recharge_at.is_(None), 0), else_=literal(auto_limit)))


def limit_of(wallet: Dict[str, Any], auto_limit: int) -> int:
    if wallet.get("extra_limit_paise") is not None:
        return wallet["extra_limit_paise"]
    return auto_limit if wallet.get("first_recharge_at") else 0


def can_spend(wallet: Dict[str, Any], auto_limit: int) -> int:
    return wallet["balance_paise"] - wallet["held_paise"] + limit_of(wallet, auto_limit)


class Ledger:
    # ---------- Wallets ----------

    async def wallet_of(self, owner: Owner, name: Optional[str] = None) -> Dict[str, Any]:
        """The owner's wallet, made empty the first time it is asked for."""
        found = await self.find(owner)
        if found:
            return found
        now = utcnow()
        try:
            async with get_engine().begin() as conn:
                made = await conn.execute(wallets.insert().values(
                    name=name, balance_paise=0, held_paise=0, created_at=now, updated_at=now))
                await conn.execute(owners.insert().values(kind=owner[0], owner_id=owner[1],
                                                          wallet_id=made.inserted_primary_key[0]))
        except IntegrityError:
            pass  # made by someone else at the same moment
        return await self.find(owner)

    async def find(self, owner: Owner) -> Optional[Dict[str, Any]]:
        query = select(wallets).join(owners, owners.c.wallet_id == wallets.c.id).where(
            and_(owners.c.kind == owner[0], owners.c.owner_id == owner[1]))
        async with get_engine().connect() as conn:
            return _row((await conn.execute(query)).first())

    async def get(self, wallet_id: int, conn: Optional[AsyncConnection] = None, lock: bool = False) -> Optional[Dict[str, Any]]:
        query = select(wallets).where(wallets.c.id == wallet_id)
        async with transaction(conn) as c:
            return _row((await c.execute(query.with_for_update() if lock else query)).first())

    async def all_wallets(self) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(wallets).order_by(wallets.c.id))]
            who = [_row(r) for r in await conn.execute(select(owners))]
        for row in rows:
            row["owners"] = [{"kind": o["kind"], "owner_id": o["owner_id"]} for o in who if o["wallet_id"] == row["id"]]
        return rows

    async def owners_of(self, wallet_id: int) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(owners.c.kind, owners.c.owner_id).where(owners.c.wallet_id == wallet_id))
            return [dict(r._mapping) for r in rows]

    async def change_wallet(self, wallet_id: int, **values: Any) -> Optional[Dict[str, Any]]:
        """Limits and switches only; money moves through the book."""
        assert not {"balance_paise", "held_paise"} & set(values)
        async with get_engine().begin() as conn:
            await conn.execute(update(wallets).where(wallets.c.id == wallet_id).values(updated_at=utcnow(), **values))
            return _row((await conn.execute(select(wallets).where(wallets.c.id == wallet_id))).first())

    async def share(self, owner: Owner, wallet_id: int) -> bool:
        """Put an owner on another wallet (one client with a shop and a boutique). Only while its own is unused."""
        async with get_engine().begin() as conn:
            current = (await conn.execute(select(owners.c.wallet_id).where(
                and_(owners.c.kind == owner[0], owners.c.owner_id == owner[1])).with_for_update())).scalar()
            if current is None:
                await conn.execute(owners.insert().values(kind=owner[0], owner_id=owner[1], wallet_id=wallet_id))
                return True
            for table in (entries, payins, razorpay_recharges):
                if (await conn.execute(select(table.c.id).where(table.c.wallet_id == current).limit(1))).first():
                    return current == wallet_id
            await conn.execute(update(owners).where(
                and_(owners.c.kind == owner[0], owners.c.owner_id == owner[1])).values(wallet_id=wallet_id))
            return True

    # ---------- The one way money moves ----------

    async def _move(self, conn: AsyncConnection, wallet_id: int, kind: str, key: str, *, amount: int = 0, held: int = 0,
                    by: str, must_afford: Optional[int] = None, **details: Any) -> Dict[str, Any]:
        """Change the totals and add the line. `must_afford` = the usual extra limit: refuse the move
        when the wallet cannot spend that much. Late charges leave it out: they always land."""
        change = update(wallets).where(wallets.c.id == wallet_id)
        if must_afford is not None:
            change = change.where(wallets.c.balance_paise - wallets.c.held_paise + _limit(must_afford) >= held - amount)
        totals = (await conn.execute(change.values(
            balance_paise=wallets.c.balance_paise + amount, held_paise=wallets.c.held_paise + held, updated_at=utcnow(),
        ).returning(wallets.c.balance_paise, wallets.c.held_paise))).first()
        if totals is None:
            wallet = _row((await conn.execute(select(wallets).where(wallets.c.id == wallet_id))).first())
            if wallet is None:
                raise LookupError(f"No wallet {wallet_id}")
            raise NotEnoughMoney(held - amount, can_spend(wallet, must_afford or 0))
        line = dict(wallet_id=wallet_id, kind=kind, key=key, amount_paise=amount, held_paise=held,
                    balance_after=totals.balance_paise, held_after=totals.held_paise, by=by, created_at=utcnow(), **details)
        line["id"] = (await conn.execute(entries.insert().values(**line))).inserted_primary_key[0]
        return line

    async def add(self, wallet_id: int, kind: str, key: str, amount: int, by: str, *, must_afford: Optional[int] = None,
                  conn: Optional[AsyncConnection] = None, **details: Any) -> Tuple[Dict[str, Any], bool]:
        """One line on the balance. (line, True), or (the line already there, False) when this key has landed."""
        there = await self.entry(key, conn)
        if there:
            return there, False
        if conn is not None:  # part of a bigger step: a clash there undoes the whole step
            return await self._move(conn, wallet_id, kind, key, amount=amount, by=by, must_afford=must_afford, **details), True
        try:
            async with get_engine().begin() as own:
                return await self._move(own, wallet_id, kind, key, amount=amount, by=by, must_afford=must_afford, **details), True
        except IntegrityError:
            there = await self.entry(key)
            if there is None:
                raise
            return there, False

    async def entry(self, key: str, conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        async with transaction(conn) as c:
            return _row((await c.execute(select(entries).where(entries.c.key == key))).first())

    async def list_entries(self, wallet_id: int, before: Optional[int] = None, limit: int = 50,
                           ref: Optional[Ref] = None) -> List[Dict[str, Any]]:
        query = select(entries).where(entries.c.wallet_id == wallet_id)
        if before:
            query = query.where(entries.c.id < before)
        if ref:
            query = query.where(and_(entries.c.ref_kind == ref[0], entries.c.ref_id == ref[1]))
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(query.order_by(entries.c.id.desc()).limit(limit))]

    # ---------- Hold -> charge or release ----------

    async def live_hold(self, ref: Ref, conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        return await self._hold(and_(holds.c.ref_kind == ref[0], holds.c.ref_id == ref[1], holds.c.state == "HELD"), conn)

    async def last_hold(self, ref: Ref, conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        """What this parcel was charged; else what is held; released ones only when there is nothing else."""
        return await self._hold(and_(holds.c.ref_kind == ref[0], holds.c.ref_id == ref[1]), conn,
                                (holds.c.state, holds.c.id.desc()))  # CHARGED, HELD, RELEASED: in that order

    async def _hold(self, where, conn=None, order=()) -> Optional[Dict[str, Any]]:
        async with transaction(conn) as c:
            return _row((await c.execute(select(holds).where(where).order_by(*order).limit(1))).first())

    async def hold(self, wallet_id: int, ref: Ref, price: Dict[str, int], auto_limit: int, by: str = "booking") -> Dict[str, Any]:
        """Set the price aside. The same parcel asked twice gets the hold it has. Raises NotEnoughMoney."""
        live = await self.live_hold(ref)
        if live:
            return live
        try:
            async with get_engine().begin() as conn:
                row = dict(wallet_id=wallet_id, ref_kind=ref[0], ref_id=ref[1], state="HELD", refunded_paise=0, created_at=utcnow(),
                           **{k: price[k] for k in ("price_paise", "cost_paise", "margin_paise", "gst_paise", "return_paise")})
                row["id"] = (await conn.execute(holds.insert().values(**row))).inserted_primary_key[0]
                await self._move(conn, wallet_id, "hold", f"hold:{row['id']}", held=price["price_paise"], by=by,
                                 must_afford=auto_limit, ref_kind=ref[0], ref_id=ref[1], hold_id=row["id"])
                return row
        except IntegrityError:
            live = await self.live_hold(ref)
            if live is None:
                raise
            return live

    async def _settle(self, conn: AsyncConnection, ref: Ref, to: str) -> Optional[Dict[str, Any]]:
        """HELD -> `to`, by whoever gets there first; None when nothing is held."""
        live = await self.live_hold(ref, conn)
        if live is None:
            return None
        done = await conn.execute(update(holds).where(and_(holds.c.id == live["id"], holds.c.state == "HELD")).values(
            state=to, settled_at=utcnow()))
        return live if done.rowcount else None

    async def charge(self, ref: Ref, by: str = "booking", conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        """The parcel is booked: the money held is spent."""
        async with transaction(conn) as c:
            hold = await self._settle(c, ref, "CHARGED")
            if hold:
                await self._move(c, hold["wallet_id"], "charge", f"charge:{hold['id']}", amount=-hold["price_paise"],
                                 held=-hold["price_paise"], by=by, ref_kind=ref[0], ref_id=ref[1], hold_id=hold["id"])
            return hold

    async def release(self, ref: Ref, reason: str, by: str = "booking", conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        """Nothing was booked: the money held can be spent again."""
        async with transaction(conn) as c:
            hold = await self._settle(c, ref, "RELEASED")
            if hold:
                await self._move(c, hold["wallet_id"], "release", f"release:{hold['id']}", held=-hold["price_paise"], by=by,
                                 reason=reason, ref_kind=ref[0], ref_id=ref[1], hold_id=hold["id"])
            return hold

    async def refund(self, ref: Ref, kind: str, reason: str, by: str, amount: Optional[int] = None, key: Optional[str] = None,
                     conn: Optional[AsyncConnection] = None) -> Optional[Dict[str, Any]]:
        """Give back all (amount=None) or part of what this parcel was charged; never more than that in total."""
        async with transaction(conn) as c:
            hold = await self.last_hold(ref, c)
            if hold is None or hold["state"] != "CHARGED":
                return None
            key = key or f"{kind}:{hold['id']}"
            there = await self.entry(key, c)
            if there:
                return there
            left = hold["price_paise"] - hold["refunded_paise"]
            give = left if amount is None else amount
            if give <= 0 or give > left:
                if amount is None:
                    return None
                raise ValueError(f"At most {left} paise of this parcel's charge can still be given back")
            done = await c.execute(update(holds).where(and_(
                holds.c.id == hold["id"], holds.c.refunded_paise == hold["refunded_paise"])).values(
                refunded_paise=hold["refunded_paise"] + give))
            if not done.rowcount:
                raise ValueError("This parcel's money is being changed by someone else. Try again.")
            return await self._move(c, hold["wallet_id"], kind, key, amount=give, by=by, reason=reason,
                                    ref_kind=ref[0], ref_id=ref[1], hold_id=hold["id"])

    async def holds_for(self, kind: str, ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """{ref_id: the hold that counts} for several parcels."""
        if not ids:
            return {}
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(holds).where(
                and_(holds.c.ref_kind == kind, holds.c.ref_id.in_(ids))).order_by(holds.c.id))]
        found: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            if row["state"] != "RELEASED" or row["ref_id"] not in found:
                found[row["ref_id"]] = row
        return found

    async def live_holds(self, kind: str, older_than: datetime) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(holds).where(and_(
                holds.c.ref_kind == kind, holds.c.state == "HELD", holds.c.created_at < older_than)))]

    # ---------- The nightly check ----------

    async def check(self) -> List[Dict[str, Any]]:
        """Wallets whose lines do not add up to their totals, or whose holds do not add up to the held money."""
        sums = select(entries.c.wallet_id, func.sum(entries.c.amount_paise).label("balance"),
                      func.sum(entries.c.held_paise).label("held")).group_by(entries.c.wallet_id).subquery()
        live = select(holds.c.wallet_id, func.sum(holds.c.price_paise).label("held")).where(
            holds.c.state == "HELD").group_by(holds.c.wallet_id).subquery()
        book, book_held, live_held = (func.coalesce(x, 0) for x in (sums.c.balance, sums.c.held, live.c.held))
        query = select(wallets.c.id, wallets.c.name, wallets.c.balance_paise, wallets.c.held_paise, book.label("lines_balance"),
                       book_held.label("lines_held"), live_held.label("live_holds")).outerjoin(
            sums, sums.c.wallet_id == wallets.c.id).outerjoin(live, live.c.wallet_id == wallets.c.id).where(
            or_(wallets.c.balance_paise != book, wallets.c.held_paise != book_held, wallets.c.held_paise != live_held))
        async with get_engine().connect() as conn:
            return [{k: int(v) if k not in ("name",) else v for k, v in r._mapping.items()} for r in await conn.execute(query)]


ledger = Ledger()
