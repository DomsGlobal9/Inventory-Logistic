"""Database access for boutiques' quotes and shipments (SQLAlchemy Core, Postgres and SQLite)."""
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from sqlalchemy import and_, delete, select, update
from sqlalchemy.exc import IntegrityError
from src.boutique_app.models import boutique_quotes as quotes, boutique_shipments as shipments, boutiques
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow


class DuplicateOrderNumber(Exception):
    """A shipment with this order number exists already (partners refuse a number twice)."""


def _with_boutique():
    return select(shipments, boutiques.c.name.label("boutique_name")).join(
        boutiques, boutiques.c.boutique_id == shipments.c.boutique_id)


class ShipmentRepository:
    # ---------- Quotes ----------

    async def save_quotes(self, rows: List[Dict[str, Any]], older_than: datetime) -> None:
        """Store the options just shown, and forget expired ones."""
        now = utcnow()
        async with get_engine().begin() as conn:
            await conn.execute(delete(quotes).where(quotes.c.created_at < older_than))
            if rows:
                await conn.execute(quotes.insert(), [{**row, "created_at": now} for row in rows])

    async def get_quote(self, quote_id: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(quotes).where(quotes.c.quote_id == quote_id))).first())

    # ---------- Shipments ----------

    async def insert_shipment(self, values: Dict[str, Any]) -> Dict[str, Any]:
        now = utcnow()
        try:
            async with get_engine().begin() as conn:
                result = await conn.execute(shipments.insert().values(created_at=now, updated_at=now, **values))
                shipment_id = result.inserted_primary_key[0]
        except IntegrityError as exc:
            raise DuplicateOrderNumber(values.get("order_number")) from exc
        return await self.get_shipment(shipment_id)

    async def update_shipment(self, shipment_id: int, values: Dict[str, Any]) -> Dict[str, Any]:
        async with get_engine().begin() as conn:
            await conn.execute(update(shipments).where(shipments.c.id == shipment_id)
                               .values(updated_at=utcnow(), **values))
        return await self.get_shipment(shipment_id)

    async def get_shipment(self, shipment_id: int) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(_with_boutique().where(shipments.c.id == shipment_id))).first())

    async def list_shipments(self, boutique_id: Optional[str] = None, statuses: Optional[Iterable[str]] = None,
                             ids: Optional[Iterable[int]] = None, order_number: Optional[str] = None,
                             awbs: Optional[Iterable[str]] = None, limit: int = 500) -> List[Dict[str, Any]]:
        query = _with_boutique()
        conditions = []
        if boutique_id is not None:
            conditions.append(shipments.c.boutique_id == boutique_id)
        if statuses:
            conditions.append(shipments.c.status.in_(list(statuses)))
        if ids is not None:
            conditions.append(shipments.c.id.in_(list(ids)))
        if order_number:
            conditions.append(shipments.c.order_number == order_number)
        if awbs is not None:
            conditions.append(shipments.c.awb.in_(list(awbs)))
        if conditions:
            query = query.where(and_(*conditions))
        async with get_engine().connect() as conn:
            rows = await conn.execute(query.order_by(shipments.c.created_at.desc(), shipments.c.id.desc()).limit(limit))
            return [_row(r) for r in rows]
