"""Database access for the Inventory integration (SQLAlchemy Core, works on Postgres and SQLite)."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncConnection
from src.config.inventory_config import TRACKING_SYNC_SECONDS
from src.core.db import get_engine
from src.inventory_app.models import events, parcels, pickups, shops, updates
from src.inventory_app.schemas import FINAL_STATUSES, InventoryEventBatch


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite hands datetimes back without a timezone; everything we store is UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _row(row: Any) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    data = dict(row._mapping)
    return {k: aware(v) if isinstance(v, datetime) else v for k, v in data.items()}


def _insert_ignoring_duplicates(conn: AsyncConnection, table, values: Dict[str, Any], keys: List[str]):
    """INSERT … ON CONFLICT DO NOTHING, in the database's own dialect."""
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    return insert(table).values(**values).on_conflict_do_nothing(index_elements=keys)


class InventoryRepository:
    # ---------- Shops ----------

    async def set_shop(self, client_id: str, enabled: bool, name: Optional[str] = None) -> Dict[str, Any]:
        now = utcnow()
        async with get_engine().begin() as conn:
            existing = (await conn.execute(select(shops).where(shops.c.client_id == client_id))).first()
            changes: Dict[str, Any] = {"enabled": enabled}
            if name is not None:
                changes["name"] = name
            changes["enabled_at" if enabled else "disabled_at"] = now
            if existing is None:
                await conn.execute(shops.insert().values(client_id=client_id, created_at=now, **changes))
            else:
                await conn.execute(update(shops).where(shops.c.client_id == client_id).values(**changes))
            return _row((await conn.execute(select(shops).where(shops.c.client_id == client_id))).first())

    async def ensure_shop(self, conn: AsyncConnection, client_id: str) -> None:
        """A shop we hear about first through its parcels (switched on elsewhere): record it."""
        await conn.execute(_insert_ignoring_duplicates(
            conn, shops, {"client_id": client_id, "enabled": True, "enabled_at": utcnow(), "created_at": utcnow()}, ["client_id"]))

    async def get_shop(self, client_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(shops).where(shops.c.client_id == client_id))).first())

    async def list_shops(self) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(shops).order_by(shops.c.created_at))
            return [_row(r) for r in rows]

    # ---------- Pickups ----------

    async def set_pickup(self, client_id: str, location_id: str, values: Dict[str, Any]) -> Dict[str, Any]:
        now = utcnow()
        where = and_(pickups.c.client_id == client_id, pickups.c.location_id == location_id)
        async with get_engine().begin() as conn:
            await self.ensure_shop(conn, client_id)
            existing = (await conn.execute(select(pickups.c.id).where(where))).first()
            if existing is None:
                await conn.execute(pickups.insert().values(client_id=client_id, location_id=location_id, updated_at=now, **values))
            else:
                await conn.execute(update(pickups).where(where).values(updated_at=now, **values))
            return _row((await conn.execute(select(pickups).where(where))).first())

    async def get_pickup(self, client_id: str, location_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            row = (await conn.execute(select(pickups).where(
                and_(pickups.c.client_id == client_id, pickups.c.location_id == location_id)))).first()
            return _row(row)

    async def list_pickups(self, client_id: str) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(pickups).where(pickups.c.client_id == client_id).order_by(pickups.c.id))
            return [_row(r) for r in rows]

    # ---------- Events and parcels ----------

    async def store_events(self, batch: InventoryEventBatch, delivery_id: Optional[str]) -> Tuple[List[str], List[str], List[str]]:
        """Store each event once. Returns (new event ids, repeated event ids, new parcel ids)."""
        new, repeated, new_parcels = [], [], []
        now = utcnow()
        async with get_engine().begin() as conn:
            await self.ensure_shop(conn, batch.clientId)
            for event in batch.events:
                stored = await conn.execute(_insert_ignoring_duplicates(conn, events, {
                    "id": event.id, "client_id": batch.clientId, "sequence": event.sequence, "kind": event.kind,
                    "occurred_at": event.occurredAt, "payload": event.payload, "delivery_id": delivery_id,
                    "received_at": now,
                }, ["id"]))
                if not stored.rowcount:
                    repeated.append(event.id)
                    continue
                new.append(event.id)
                parcel_id = str(event.payload.get("parcel_id") or "").strip()
                if event.kind == "parcel.ready" and parcel_id:
                    created = await conn.execute(_insert_ignoring_duplicates(conn, parcels, {
                        "parcel_id": parcel_id, "client_id": batch.clientId, "event_id": event.id,
                        "order_number": _text(event.payload.get("order_number"), 60),
                        "dispatch_number": _text(event.payload.get("dispatch_number"), 60),
                        "payload": event.payload,
                        "state": "WAITING_FOR_COURIER" if event.payload.get("choose_courier") is True else "READY",
                        "received_at": now, "updated_at": now,
                    }, ["parcel_id"]))
                    if created.rowcount:
                        new_parcels.append(parcel_id)
        return new, repeated, new_parcels

    async def get_parcel(self, parcel_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(parcels).where(parcels.c.parcel_id == parcel_id))).first())

    async def list_parcels(self, client_id: Optional[str] = None, state: Optional[str] = None,
                           limit: int = 50, offset: int = 0) -> Tuple[int, List[Dict[str, Any]]]:
        conditions = []
        if client_id:
            conditions.append(parcels.c.client_id == client_id)
        if state:
            conditions.append(parcels.c.state == state)
        where = and_(*conditions) if conditions else None
        async with get_engine().connect() as conn:
            count = select(func.count()).select_from(parcels)
            query = select(parcels).order_by(parcels.c.received_at.desc()).limit(limit).offset(offset)
            if where is not None:
                count, query = count.where(where), query.where(where)
            total = (await conn.execute(count)).scalar_one()
            return total, [_row(r) for r in await conn.execute(query)]

    async def update_parcel(self, parcel_id: str, **values: Any) -> None:
        async with get_engine().begin() as conn:
            await conn.execute(update(parcels).where(parcels.c.parcel_id == parcel_id).values(updated_at=utcnow(), **values))

    async def change_status(self, conn: AsyncConnection, parcel_id: str, before: Optional[str], status: str, at: datetime) -> bool:
        """The parcel's new status, only if it is still where the caller saw it."""
        done = await conn.execute(update(parcels).where(and_(
            parcels.c.parcel_id == parcel_id, parcels.c.status.is_(None) if before is None else parcels.c.status == before,
        )).values(status=status, status_at=at, tracked_at=utcnow(), updated_at=utcnow()))
        return done.rowcount == 1

    async def ready_parcels(self, limit: int = 20) -> List[str]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(parcels.c.parcel_id).where(parcels.c.state == "READY")
                                      .order_by(parcels.c.received_at).limit(limit))
            return [r.parcel_id for r in rows]

    @staticmethod
    def _due(tracked_before: datetime, provider: Optional[str] = None):
        return and_(
            parcels.c.provider == provider if provider else parcels.c.provider.is_not(None), parcels.c.state == "BOOKED", parcels.c.awb.is_not(None),
            or_(parcels.c.status.is_(None), parcels.c.status.not_in(list(FINAL_STATUSES))),
            or_(parcels.c.tracked_at.is_(None), parcels.c.tracked_at < tracked_before))

    async def count_to_track(self, provider: str) -> int:
        async with get_engine().connect() as conn:
            return (await conn.execute(select(func.count()).select_from(parcels).where(
                self._due(utcnow() - timedelta(seconds=TRACKING_SYNC_SECONDS), provider)))).scalar_one()

    async def parcels_to_track(self, tracked_before: datetime, limit: int = 50, provider: Optional[str] = None) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            rows = await conn.execute(select(parcels).where(self._due(tracked_before, provider)).order_by(parcels.c.tracked_at.is_not(None), parcels.c.tracked_at).limit(limit))
            return [_row(r) for r in rows]

    # ---------- The outbox ----------

    async def queue_update(self, parcel_id: str, client_id: str, body: Dict[str, Any]) -> int:
        now = utcnow()
        async with get_engine().begin() as conn:
            result = await conn.execute(updates.insert().values(
                parcel_id=parcel_id, client_id=client_id, body=body, state="PENDING", attempts=0,
                next_attempt_at=now, created_at=now))
            return result.inserted_primary_key[0]

    async def due_updates(self, now: datetime, parcel_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """The oldest pending update of each parcel, if it is due. A later update never overtakes an earlier one."""
        query = select(updates).where(updates.c.state == "PENDING").order_by(updates.c.id)
        if parcel_id:
            query = query.where(updates.c.parcel_id == parcel_id)
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(query)]
        first: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            first.setdefault(row["parcel_id"], row)
        due = [r for r in first.values() if r["next_attempt_at"] <= now]
        return sorted(due, key=lambda r: r["id"])[:limit]

    async def mark_update(self, update_id: int, **values: Any) -> None:
        async with get_engine().begin() as conn:
            await conn.execute(update(updates).where(updates.c.id == update_id).values(**values))

    async def update_counts(self, parcel_ids: List[str]) -> Dict[str, Dict[str, int]]:
        if not parcel_ids:
            return {}
        async with get_engine().connect() as conn:
            rows = await conn.execute(
                select(updates.c.parcel_id, updates.c.state, func.count())
                .where(and_(updates.c.parcel_id.in_(parcel_ids), updates.c.state.in_(["PENDING", "FAILED"])))
                .group_by(updates.c.parcel_id, updates.c.state))
            counts: Dict[str, Dict[str, int]] = {}
            for parcel_id, state, n in rows:
                counts.setdefault(parcel_id, {})[state] = n
            return counts


def _text(value: Any, limit: int) -> Optional[str]:
    return None if value in (None, "") else str(value)[:limit]


inventory_repository = InventoryRepository()
