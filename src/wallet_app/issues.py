"""What staff have to look at: one open row per thing, however often it is noticed."""
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app.models import staff_issues as issues


async def open_issue(kind: str, key: str, message: str, severity: str = "warn", data: Optional[Dict[str, Any]] = None) -> None:
    now = utcnow()
    live = and_(issues.c.key == key, issues.c.state == "OPEN")
    values = {"message": message, "severity": severity, "data": data, "updated_at": now}
    async with get_engine().begin() as conn:
        if (await conn.execute(update(issues).where(live).values(**values))).rowcount:
            return
    try:
        async with get_engine().begin() as conn:
            await conn.execute(issues.insert().values(kind=kind, key=key, state="OPEN", opened_at=now, **values))
    except IntegrityError:
        pass  # noticed by another process at the same moment


async def close_issue(key: str, by: str = "system", note: Optional[str] = None) -> bool:
    async with get_engine().begin() as conn:
        done = await conn.execute(update(issues).where(and_(issues.c.key == key, issues.c.state == "OPEN")).values(
            state="CLOSED", closed_at=utcnow(), closed_by=by, closed_note=note))
        return done.rowcount > 0


async def delivery_failed(kind: str, ref_id: str, status: str, provider: str, what: str) -> None:
    """Shiprocket takes no answer from us after a failed delivery, so the shop has no button: staff ring and arrange
    it in Shiprocket's panel. Open while it stands at failed; whatever comes next settles it. `what` names the parcel."""
    key = f"delivery-failed:{kind}:{ref_id}"
    if status == "FAILED_ATTEMPT" and provider == "shiprocket":
        await open_issue("delivery-failed", key, f"{what}. Agree a day with the customer, then answer it in Shiprocket's panel.")
    else:
        await close_issue(key, note=f"The courier says: {status.replace('_', ' ').lower()}")


async def close_by_id(issue_id: int, by: str, note: Optional[str]) -> Optional[Dict[str, Any]]:
    async with get_engine().begin() as conn:
        await conn.execute(update(issues).where(and_(issues.c.id == issue_id, issues.c.state == "OPEN")).values(
            state="CLOSED", closed_at=utcnow(), closed_by=by, closed_note=note))
        return _row((await conn.execute(select(issues).where(issues.c.id == issue_id))).first())


async def list_issues(state: str = "OPEN", kind: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    query = select(issues).where(issues.c.state == state)
    if kind:
        query = query.where(issues.c.kind == kind)
    async with get_engine().connect() as conn:
        return [_row(r) for r in await conn.execute(query.order_by(issues.c.id.desc()).limit(limit))]
