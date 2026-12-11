"""Database access for boutiques and their pickups (SQLAlchemy Core, Postgres and SQLite)."""
from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional
from sqlalchemy import and_, func, or_, select, update
from src.boutique_app.models import boutique_pickups as pickups, boutiques
from src.boutique_app.schemas import READY, RETIRED
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow


def _with_boutique():
    return select(pickups, boutiques.c.name.label("boutique_name")).join(
        boutiques, boutiques.c.boutique_id == pickups.c.boutique_id)


class BoutiqueRepository:
    # ---------- Boutiques ----------

    async def upsert_boutique(self, boutique_id: str, name: str) -> Dict[str, Any]:
        now = utcnow()
        where = boutiques.c.boutique_id == boutique_id
        async with get_engine().begin() as conn:
            if (await conn.execute(select(boutiques.c.boutique_id).where(where))).first() is None:
                await conn.execute(boutiques.insert().values(boutique_id=boutique_id, name=name,
                                                             created_at=now, updated_at=now))
            else:
                await conn.execute(update(boutiques).where(where).values(name=name, updated_at=now))
            return _row((await conn.execute(select(boutiques).where(where))).first())

    async def get_boutique(self, boutique_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(boutiques).where(boutiques.c.boutique_id == boutique_id))).first())

    # ---------- Pickups ----------

    async def get_pickup(self, pickup_id: int) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(_with_boutique().where(pickups.c.id == pickup_id))).first())

    async def list_pickups(self, boutique_id: Optional[str] = None, statuses: Optional[Iterable[str]] = None,
                           exclude: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        query = _with_boutique()
        if boutique_id is not None:
            query = query.where(pickups.c.boutique_id == boutique_id)
        if statuses:
            query = query.where(pickups.c.status.in_(list(statuses)))
        if exclude:
            query = query.where(pickups.c.status.not_in(list(exclude)))
        async with get_engine().connect() as conn:
            rows = await conn.execute(query.order_by(pickups.c.created_at, pickups.c.id))
            return [_row(r) for r in rows]

    async def insert_pickup(self, values: Dict[str, Any]) -> Dict[str, Any]:
        now = utcnow()
        async with get_engine().begin() as conn:
            result = await conn.execute(pickups.insert().values(created_at=now, updated_at=now, **values))
            pickup_id = result.inserted_primary_key[0]
        return await self.get_pickup(pickup_id)

    async def update_pickup(self, pickup_id: int, values: Dict[str, Any]) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            await conn.execute(update(pickups).where(pickups.c.id == pickup_id).values(updated_at=utcnow(), **values))
        return await self.get_pickup(pickup_id)

    async def claim(self, pickup_id: int) -> Optional[int]:
        """Registering it starts now: which try this is, or None while someone else is at it."""
        now = utcnow()
        async with get_engine().begin() as conn:
            done = await conn.execute(update(pickups).where(and_(
                pickups.c.id == pickup_id, or_(pickups.c.busy_until.is_(None), pickups.c.busy_until < now),
            )).values(busy_until=now + timedelta(minutes=10), tries=func.coalesce(pickups.c.tries, 0) + 1))
            return (await conn.execute(select(pickups.c.tries).where(pickups.c.id == pickup_id))).scalar() if done.rowcount else None

    async def pending_replacement(self, pickup_id: int) -> Optional[Dict[str, Any]]:
        """A newer version of this pickup that is not settled yet (waiting, rejected or verifying)."""
        async with get_engine().connect() as conn:
            row = (await conn.execute(_with_boutique().where(and_(
                pickups.c.replaces_id == pickup_id, pickups.c.status.not_in([READY, RETIRED])))
                .order_by(pickups.c.id.desc()))).first()
            return _row(row)

    async def make_default(self, boutique_id: str, pickup_id: int) -> None:
        """This pickup becomes the boutique's only default."""
        now = utcnow()
        async with get_engine().begin() as conn:
            await conn.execute(update(pickups).where(and_(pickups.c.boutique_id == boutique_id, pickups.c.is_default))
                               .values(is_default=False, updated_at=now))
            await conn.execute(update(pickups).where(pickups.c.id == pickup_id).values(is_default=True, updated_at=now))

    async def has_default(self, boutique_id: str) -> bool:
        async with get_engine().connect() as conn:
            row = (await conn.execute(select(pickups.c.id).where(and_(
                pickups.c.boutique_id == boutique_id, pickups.c.is_default, pickups.c.status == READY)))).first()
            return row is not None

    async def retire(self, pickup_ids: Iterable[int]) -> None:
        ids = [i for i in pickup_ids if i]
        if not ids:
            return
        now = utcnow()
        async with get_engine().begin() as conn:
            await conn.execute(update(pickups).where(pickups.c.id.in_(ids))
                               .values(status=RETIRED, is_default=False, retired_at=now, updated_at=now))

    async def replace(self, old_id: int, new_id: int) -> None:
        """A new version is READY: it takes the old one's place (and its default), the old one retires."""
        now = utcnow()
        async with get_engine().begin() as conn:
            old = (await conn.execute(select(pickups.c.is_default).where(pickups.c.id == old_id))).first()
            await conn.execute(update(pickups).where(pickups.c.id == old_id)
                               .values(status=RETIRED, is_default=False, retired_at=now, updated_at=now))
            if old is not None and old.is_default:
                await conn.execute(update(pickups).where(pickups.c.id == new_id).values(is_default=True, updated_at=now))
