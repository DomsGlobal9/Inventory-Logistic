"""Database access for booking parcels safely (SQLAlchemy Core, Postgres and SQLite)."""
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from sqlalchemy import and_, func, or_, select, update
from src.core.db import get_engine
from src.inventory_app.booking_models import booking_attempts as attempts, parcel_bookings as bookings, parcel_history as history
from src.inventory_app.models import parcels
from src.inventory_app.repository import _insert_ignoring_duplicates, _row, utcnow
from src.wallet_app.ledger import transaction


class BookingRepository:
    # ---------- What booking knows about a parcel ----------

    async def booking(self, parcel_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(bookings).where(bookings.c.parcel_id == parcel_id))).first())

    async def start(self, parcel_id: str) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            await conn.execute(_insert_ignoring_duplicates(conn, bookings, {
                "parcel_id": parcel_id, "round": 1, "price_changed": False, "extra_approved": False, "checks": 0,
                "cod_paise": 0, "updated_at": utcnow()}, ["parcel_id"]))
            return _row((await conn.execute(select(bookings).where(bookings.c.parcel_id == parcel_id))).first())

    async def save(self, parcel_id: str, conn=None, **values: Any) -> None:
        async with transaction(conn) as c:
            await c.execute(update(bookings).where(bookings.c.parcel_id == parcel_id).values(updated_at=utcnow(), **values))

    async def bookings_for(self, parcel_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        if not parcel_ids:
            return {}
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(bookings).where(bookings.c.parcel_id.in_(parcel_ids)))]
        return {r["parcel_id"]: r for r in rows}

    # ---------- The parcel's state: always moved from a known one, so only one caller gets it ----------

    async def move(self, parcel_id: str, from_states: Iterable[str], to: str, conn=None, untouched_since: Optional[datetime] = None,
                   **values: Any) -> bool:
        where = [parcels.c.parcel_id == parcel_id, parcels.c.state.in_(list(from_states))]
        if untouched_since is not None:
            where.append(parcels.c.updated_at < untouched_since)
        async with transaction(conn) as c:
            done = await c.execute(update(parcels).where(and_(*where)).values(state=to, updated_at=utcnow(), **values))
            return done.rowcount == 1

    async def touch(self, parcel_id: str) -> None:
        """Still booking: not a parcel a stopped server left behind."""
        async with get_engine().begin() as conn:
            await conn.execute(update(parcels).where(parcels.c.parcel_id == parcel_id).values(updated_at=utcnow()))

    async def in_state(self, states: Iterable[str], client_id: Optional[str] = None, limit: int = 5000) -> List[Dict[str, Any]]:
        """Parcels in these states with their booking details, oldest first. The limit is only a guard: a
        small one would let shops that never pay hide the waiting parcels of those that do."""
        extra = [c.label(f"b_{c.name}") for c in bookings.c]
        query = select(parcels, *extra).outerjoin(bookings, bookings.c.parcel_id == parcels.c.parcel_id).where(
            parcels.c.state.in_(list(states)))
        if client_id:
            query = query.where(parcels.c.client_id == client_id)
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(query.order_by(parcels.c.received_at, parcels.c.parcel_id).limit(limit))]
        for row in rows:
            booking = {c.name: row.pop(f"b_{c.name}") for c in bookings.c}
            row["booking"] = booking if booking["parcel_id"] else None
        return rows

    async def unclear(self, stale_before: datetime) -> List[Dict[str, Any]]:
        """UNKNOWN parcels due for a check, and parcels BOOKING for longer than any booking takes."""
        now = utcnow()
        return [r for r in await self.in_state(("UNKNOWN", "BOOKING")) if (
            r["updated_at"] < stale_before if r["state"] == "BOOKING"
            else not r["booking"] or not r["booking"]["check_at"] or r["booking"]["check_at"] <= now)]

    # ---------- Attempts ----------

    async def add_attempt(self, **values: Any) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            done = await conn.execute(attempts.insert().values(state="SENT", no_balance=False, created_at=utcnow(), **values))
            return _row((await conn.execute(select(attempts).where(attempts.c.id == done.inserted_primary_key[0]))).first())

    async def settle_attempt(self, attempt_id: int, state: str, **values: Any) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            await conn.execute(update(attempts).where(attempts.c.id == attempt_id).values(state=state, settled_at=utcnow(), **values))
            return _row((await conn.execute(select(attempts).where(attempts.c.id == attempt_id))).first())

    async def note_attempt(self, attempt_id: int, message: str) -> None:
        """What the partner said, while it is still not clear what it did."""
        async with get_engine().begin() as conn:
            await conn.execute(update(attempts).where(attempts.c.id == attempt_id).values(message=message))

    async def attempts_of(self, parcel_id: str) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(attempts).where(attempts.c.parcel_id == parcel_id).order_by(attempts.c.id))]

    async def lost_attempts(self, since: datetime) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(attempts).where(
                and_(attempts.c.state == "NOT_FOUND", attempts.c.created_at >= since)))]

    async def booked_attempts(self, awbs: List[str]) -> Dict[str, Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(attempts).where(
                and_(attempts.c.state == "BOOKED", attempts.c.awb.in_(awbs))))] if awbs else []
        return {r["awb"]: r for r in rows}

    async def booked_since(self, provider: str, since: datetime) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(attempts).where(and_(
                attempts.c.provider == provider, attempts.c.state == "BOOKED", attempts.c.settled_at >= since)))]

    # ---------- Timeline ----------

    async def note_status(self, parcel_id: str, status: str, at: datetime, note: Optional[str] = None, by: Optional[str] = None,
                          conn=None) -> None:
        async with transaction(conn) as c:
            await c.execute(history.insert().values(parcel_id=parcel_id, status=status, at=at, note=note, by=by))

    async def timeline(self, parcel_id: str) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(history).where(history.c.parcel_id == parcel_id).order_by(history.c.id))]

    # ---------- Finding parcels ----------

    async def search(self, client_id: str, states: Optional[List[str]], statuses: Optional[List[str]], q: Optional[str],
                     since: Optional[datetime], until: Optional[datetime], limit: int, offset: int) -> tuple:
        where = [parcels.c.client_id == client_id]
        if states:
            where.append(parcels.c.state.in_(states))
        if statuses:
            where.append(parcels.c.status.in_(statuses))
        if since:
            where.append(parcels.c.received_at >= since)
        if until:
            where.append(parcels.c.received_at < until)
        if q:
            where.append(or_(*(c.icontains(q.strip(), autoescape=True) for c in (
                parcels.c.order_number, parcels.c.dispatch_number, parcels.c.awb))))
        async with get_engine().connect() as conn:
            total = (await conn.execute(select(func.count()).select_from(parcels).where(and_(*where)))).scalar_one()
            rows = await conn.execute(select(parcels).where(and_(*where)).order_by(
                parcels.c.received_at.desc(), parcels.c.parcel_id).limit(limit).offset(offset))
            return total, [_row(r) for r in rows]

    async def counts(self, client_id: str) -> List[tuple]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(parcels.c.state, parcels.c.status, func.count()).where(
                parcels.c.client_id == client_id).group_by(parcels.c.state, parcels.c.status))
            return [tuple(r) for r in rows]

    async def by_awb(self, awbs: List[str]) -> Dict[str, Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(parcels).where(parcels.c.awb.in_(awbs)))] if awbs else []
        return {r["awb"]: r for r in rows}


booking_repository = BookingRepository()
