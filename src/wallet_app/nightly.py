"""Once a night: do the books add up, do the partners' bills match ours, is any cash late, was anything
booked after all? Nothing is put right by itself: every difference becomes a line for staff."""
import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from src.boutique_app.models import boutique_shipments as shipments
from src.boutique_app.shipment_partners import ShipmentPartners, shipment_partners
from src.config.logistics_config import ENABLED_PROVIDERS
from src.config.wallet_config import COD_LATE_DAYS, NIGHTLY_HOUR_IST
from src.core.db import get_engine
from src.inventory_app.booking_repository import booking_repository
from src.inventory_app.models import parcels
from src.inventory_app.partners import IST, describe_error
from src.inventory_app.repository import _row, utcnow
from src.wallet_app import issues
from src.wallet_app.cod import cod_book
from src.wallet_app.ledger import ledger
from src.wallet_app.models import job_runs
from src.wallet_app.money import rupees, to_paise

logger = logging.getLogger(__name__)

MATCH_DAYS = 3          # partners bill a day or two late
SMALL_PAISE = 100       # a rupee of rounding is not a difference


async def _ours(provider: str, since) -> Dict[str, int]:
    """{awb: what we expected to pay} for the parcels and shipments booked since then."""
    costs = {a["awb"]: a["cost_paise"] for a in await booking_repository.booked_since(provider, since) if a["awb"]}
    async with get_engine().connect() as conn:
        rows = [_row(r) for r in await conn.execute(select(shipments.c.awb, shipments.c.rate, shipments.c.order_number).where(
            and_(shipments.c.provider == provider, shipments.c.booked_at >= since, shipments.c.awb.is_not(None))))]
    held = await ledger.holds_for("shipment", [r["order_number"] for r in rows])
    costs.update({r["awb"]: held[r["order_number"]]["cost_paise"] if r["order_number"] in held else to_paise(r["rate"] or 0) for r in rows})
    return costs


async def _known(awbs: List[str]) -> set:
    """Which of these are ours at all, however long ago they were booked."""
    if not awbs:
        return set()
    async with get_engine().connect() as conn:
        return {r.awb for table in (parcels, shipments)
                for r in await conn.execute(select(table.c.awb).where(table.c.awb.in_(awbs)))}


async def check_books() -> List[Dict[str, Any]]:
    """Every wallet's lines must add up to its balance."""
    wrong = await ledger.check()
    for wallet in wrong:
        await issues.open_issue("books-differ", f"books-differ:{wallet['id']}", f"Wallet {wallet['id']} ({wallet['name'] or 'no name'}) shows "
                                f"{rupees(wallet['balance_paise'])}, but its lines add up to {rupees(wallet['lines_balance'])} "
                                f"(held {rupees(wallet['held_paise'])} / {rupees(wallet['lines_held'])} / {rupees(wallet['live_holds'])}).",
                                "urgent", wallet)
    return wrong


async def match_bills(partners: ShipmentPartners, today: Optional[date] = None) -> int:
    """What the partners billed against what we booked."""
    today = today or utcnow().astimezone(IST).date()
    since, found = today - timedelta(days=MATCH_DAYS), 0
    for provider in ENABLED_PROVIDERS:
        ours = await _ours(provider, utcnow() - timedelta(days=MATCH_DAYS + 1))
        try:
            billed = await partners.billed(provider, list(ours), since, today)
        except Exception as exc:
            logger.warning("Bills of %s could not be read: %s", provider, describe_error(exc))
            continue
        known = await _known([awb for awb in billed if awb not in ours])
        for awb, amount in billed.items():
            paid = to_paise(amount)
            if awb in ours and abs(paid - ours[awb]) > SMALL_PAISE:
                found += 1
                await issues.open_issue("bill-differs", f"bill-differs:{provider}:{awb}", f"{provider} billed {rupees(paid)} for AWB {awb}; we "
                                        f"booked it at {rupees(ours[awb])}. More weight, or a return?", data={"awb": awb, "billed_paise": paid,
                                                                                                             "booked_paise": ours[awb]})
            elif awb not in ours and awb not in known and paid > 0:
                found += 1
                await issues.open_issue("bill-unknown", f"bill-unknown:{provider}:{awb}", f"{provider} billed {rupees(paid)} for AWB {awb}, which is "
                                        "not a parcel of ours. Find out who booked it.", "urgent", {"awb": awb, "billed_paise": paid})
    return found


async def look_again(partners: ShipmentPartners) -> int:
    """Attempts we gave up on because the partner did not have them: do they have them now? Then a parcel
    may have two couriers, and one must be cancelled."""
    late = 0
    for attempt in await booking_repository.lost_attempts(utcnow() - timedelta(days=2)):
        try:
            found = await partners.find(attempt["provider"], attempt["order_number"], attempt["created_at"].date())
        except Exception as exc:
            logger.warning("Looking again for %s failed: %s", attempt["order_number"], describe_error(exc))
            continue
        if found and found.get("awb"):
            late += 1
            await issues.open_issue("booked-twice", f"booked-twice:{attempt['order_number']}", f"{attempt['provider']} booked "
                                    f"{attempt['order_number']} (AWB {found['awb']}) after all, when we had given up on it. Cancel it there.",
                                    "urgent", {"parcel_id": attempt["parcel_id"], "awb": found["awb"]})
    return late


async def late_cash() -> int:
    """Delivered more than 10 days ago, and the partner has not paid us the customer's cash."""
    before, late = utcnow() - timedelta(days=COD_LATE_DAYS), 0
    for entry in await cod_book.open_parcels():
        table, key = (parcels, parcels.c.parcel_id) if entry["ref_kind"] == "parcel" else (shipments, shipments.c.order_number)
        async with get_engine().connect() as conn:
            row = _row((await conn.execute(select(table.c.status, table.c.status_at, table.c.awb, table.c.provider).where(key == entry["ref_id"]))).first())
        if row and row["status"] == "DELIVERED" and row["status_at"] < before:
            late += 1
            await issues.open_issue("cod-late", f"cod-late:{entry['ref_kind']}:{entry['ref_id']}", f"{row['provider']} has not paid "
                                    f"{rupees(entry['amount_paise'])} for AWB {row['awb']}, delivered on {row['status_at'].astimezone(IST):%d %b}.",
                                    data={"awb": row["awb"], "amount_paise": entry["amount_paise"]})
    return late


async def run(partners: ShipmentPartners = shipment_partners) -> Dict[str, Any]:
    return {"books_wrong": len(await check_books()), "bills": await match_bills(partners), "booked_twice": await look_again(partners),
            "cod_late": await late_cash()}


async def run_if_due(partners: ShipmentPartners = shipment_partners) -> Optional[Dict[str, Any]]:
    """After 2 in the morning, Indian time, and once a day however often the server restarts."""
    now = utcnow().astimezone(IST)
    if now.hour < NIGHTLY_HOUR_IST:
        return None
    try:
        async with get_engine().begin() as conn:
            await conn.execute(job_runs.insert().values(name="nightly", day=now.date().isoformat(), started_at=utcnow()))
    except IntegrityError:
        return None
    result = await run(partners)
    logger.info("Nightly check: %s", result)
    return result
