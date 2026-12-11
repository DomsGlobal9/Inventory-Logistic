"""Settings and prices. The price a shop sees is the partner's rate + our margin + GST, one final number."""
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, delete, or_, select
from src.config.wallet_config import DEFAULTS, PRICE_VALID_MINUTES
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app.models import price_quotes, price_rules, wallet_settings
from src.wallet_app.money import percent_of, to_paise


class WalletError(Exception):
    """Something to tell the caller, with the HTTP status that fits."""

    def __init__(self, status: int, message: str, data: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status, self.message, self.data = status, message, data


async def current() -> Dict[str, Any]:
    """Every setting as it is now: the starting values with the newest changes over them."""
    values = dict(DEFAULTS)
    async with get_engine().connect() as conn:
        for row in await conn.execute(select(wallet_settings.c.name, wallet_settings.c.value).order_by(wallet_settings.c.id)):
            if row.name in values:
                values[row.name] = row.value
    return values


async def change(changes: Dict[str, Any], by: str) -> Dict[str, Any]:
    now = utcnow()
    async with get_engine().begin() as conn:
        await conn.execute(wallet_settings.insert(), [
            {"name": name, "value": value, "by": by, "created_at": now} for name, value in changes.items()])
    return await current()


async def history(limit: int = 100) -> List[Dict[str, Any]]:
    async with get_engine().connect() as conn:
        return [_row(r) for r in await conn.execute(select(wallet_settings).order_by(wallet_settings.c.id.desc()).limit(limit))]


# ---------- Margin ----------

async def add_margin_rule(margin_paise: int, by: str, wallet_id: Optional[int] = None,
                          starts_at: Optional[datetime] = None) -> Dict[str, Any]:
    now = utcnow()
    async with get_engine().begin() as conn:
        done = await conn.execute(price_rules.insert().values(
            wallet_id=wallet_id, margin_paise=margin_paise, by=by, starts_at=starts_at or now, created_at=now))
        return _row((await conn.execute(select(price_rules).where(price_rules.c.id == done.inserted_primary_key[0]))).first())


async def list_margin_rules() -> List[Dict[str, Any]]:
    async with get_engine().connect() as conn:
        return [_row(r) for r in await conn.execute(select(price_rules).order_by(price_rules.c.id.desc()))]


async def margin_for(wallet_id: int, settings: Dict[str, Any]) -> int:
    """This wallet's own margin, else everyone's, else the setting. The newest rule that has started counts."""
    query = select(price_rules).where(and_(
        or_(price_rules.c.wallet_id == wallet_id, price_rules.c.wallet_id.is_(None)), price_rules.c.starts_at <= utcnow(),
    )).order_by(price_rules.c.wallet_id.is_(None), price_rules.c.starts_at.desc(), price_rules.c.id.desc()).limit(1)
    async with get_engine().connect() as conn:
        rule = (await conn.execute(query)).first()
    return rule.margin_paise if rule else settings["margin_paise"]


# ---------- The price of a parcel ----------

def has_gst(provider: Optional[str], settings: Dict[str, Any]) -> bool:
    """This partner's amounts have GST in them already."""
    return bool(settings.get(f"{provider}_rate_includes_gst"))


def gst_on(cost: int, margin: int, provider: Optional[str], settings: Dict[str, Any]) -> int:
    """The GST on this much: on our margin only when the partner's amount has GST in it already."""
    return percent_of(margin + (0 if has_gst(provider, settings) else cost), settings["gst_percent"])


def real_cost(quote: Any, settings: Dict[str, Any]) -> int:
    """What this courier costs with GST, so two partners can be compared: one's rate may have GST in it, the other's not."""
    cost = to_paise(quote.rate)
    return cost + gst_on(cost, 0, quote.provider, settings)


def price(quote: Any, margin: int, settings: Dict[str, Any]) -> Dict[str, int]:
    """All the parts, in paise, of one courier option."""
    cost = to_paise(quote.rate)
    gst = gst_on(cost, margin, quote.provider, settings)
    back = getattr(quote, "rto_charges", None)
    if back is None:  # the partner did not say: a share of the way there
        if has_gst(quote.provider, settings):  # its freight alone leaves out GST and more: the rate without the COD fee
            fee = to_paise(quote.cod_charges or 0)
            forward = cost - fee - percent_of(fee, settings["gst_percent"])
        else:
            forward = to_paise(quote.freight_charge if quote.freight_charge is not None else quote.rate)
        back_cost = percent_of(forward, settings["return_percent"])
    else:
        back_cost = to_paise(back)
    return {"cost_paise": cost, "margin_paise": margin, "gst_paise": gst, "price_paise": cost + margin + gst,
            "return_paise": back_cost + gst_on(back_cost, 0, quote.provider, settings)}


# ---------- Prices shown ----------

async def remember(wallet_id: int, prices: Dict[str, Dict[str, int]]) -> None:
    """Keep the prices that were shown ({our ID: price}), so they are the ones held if a parcel is sent soon."""
    now = utcnow()
    async with get_engine().begin() as conn:
        await conn.execute(delete(price_quotes).where(price_quotes.c.created_at < now - timedelta(days=1)))
        if prices:
            await conn.execute(price_quotes.insert(), [
                {"id": key, "wallet_id": wallet_id, "price": price, "created_at": now} for key, price in prices.items()])


def new_price_id() -> str:
    return uuid.uuid4().hex


async def shown(price_id: Optional[str], wallet_id: int) -> Optional[Dict[str, int]]:
    """The price shown under this ID, if it was this wallet's and not too long ago."""
    if not price_id:
        return None
    async with get_engine().connect() as conn:
        row = _row((await conn.execute(select(price_quotes).where(price_quotes.c.id == str(price_id)[:40]))).first())
    if row is None or row["wallet_id"] != wallet_id or row["created_at"] < utcnow() - timedelta(minutes=PRICE_VALID_MINUTES):
        return None
    return row["price"]
