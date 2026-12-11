"""Our own partner accounts: what is in them, how long it lasts, and the warning before it runs out.

Shiprocket's balance is read from Shiprocket. iThink has no call for it in our code, so staff type it
in (or a recharge they made) and the parcels booked since are taken off.
"""
import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, select
from src.boutique_app.models import boutique_shipments as shipments
from src.config.env_config import settings as env
from src.config.logistics_config import ENABLED_PROVIDERS
from src.config.wallet_config import BALANCE_READ_SECONDS, LOW_DAYS, SPEND_AVERAGE_DAYS, URGENT_DAYS
from src.core.db import get_engine
from src.inventory_app.booking_repository import booking_repository
from src.inventory_app.partners import describe_error
from src.inventory_app.repository import _row, utcnow
from src.shiprocket_app.shiprocket_account_app.services import shiprocket_account_service
from src.wallet_app import issues
from src.wallet_app.ledger import ledger
from src.wallet_app.models import partner_balances as balances
from src.wallet_app.money import rupees, to_paise

logger = logging.getLogger(__name__)

BANK = "bank"
ACCOUNTS = (*ENABLED_PROVIDERS, BANK)
NAMES = {"shiprocket": "Shiprocket", "ithink": "iThink", BANK: "bank"}


async def read_partner(provider: str) -> Optional[int]:
    """The balance as the partner says it, in paise. None when it cannot be asked (swapped in tests)."""
    if provider == "shiprocket" and env.USEREMAIL:
        return to_paise((await shiprocket_account_service.get_wallet_balance())["balance"])
    return None


class Balances:
    def __init__(self, read=read_partner):
        self.read = read

    async def latest(self, account: str) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(balances).where(balances.c.account == account).order_by(
                balances.c.id.desc()).limit(1))).first())

    async def spent_since(self, provider: str, since) -> int:
        """What the parcels booked since then cost us, shops' and boutiques'."""
        total = sum(a["cost_paise"] for a in await booking_repository.booked_since(provider, since))
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(shipments.c.order_number, shipments.c.rate).where(
                and_(shipments.c.provider == provider, shipments.c.booked_at >= since)))]
        # A boutique on a wallet has its price in `rate`; our cost is with its hold.
        held = await ledger.holds_for("shipment", [r["order_number"] for r in rows])
        return total + sum(held[r["order_number"]]["cost_paise"] if r["order_number"] in held else to_paise(r["rate"] or 0) for r in rows)

    async def estimate(self, account: str) -> Optional[int]:
        """What should be in the account now. None when nobody has ever said."""
        last = await self.latest(account)
        if last is None:
            return None
        return last["balance_paise"] - (0 if account == BANK else await self.spent_since(account, last["recorded_at"]))

    async def record(self, account: str, balance: int, by: str, source: str = "STAFF", note: Optional[str] = None,
                     came_in: Optional[bool] = None) -> Dict[str, Any]:
        before = await self.estimate(account)
        rose = came_in if came_in is not None else (before is not None and balance > before)
        async with get_engine().begin() as conn:
            done = await conn.execute(balances.insert().values(account=account, balance_paise=balance, rose=rose, source=source,
                                                               note=note, by=by, recorded_at=utcnow()))
            return _row((await conn.execute(select(balances).where(balances.c.id == done.inserted_primary_key[0]))).first())

    async def add_recharge(self, account: str, amount: int, by: str, note: Optional[str] = None) -> Dict[str, Any]:
        """Staff recharged our account: the waiting parcels are tried again."""
        return await self.record(account, (await self.estimate(account) or 0) + amount, by, note=note, came_in=True)

    async def rose_since(self, when) -> bool:
        async with get_engine().connect() as conn:
            return (await conn.execute(select(balances.c.id).where(and_(
                balances.c.rose.is_(True), balances.c.recorded_at > when)).limit(1))).first() is not None

    async def known_empty(self, provider: str, cost: int) -> bool:
        """Only when the partner itself said so lately; a typed-in balance may be old, so then we just try."""
        last = await self.latest(provider)
        if last is None or last["source"] != "PARTNER" or last["recorded_at"] < utcnow() - timedelta(seconds=2 * BALANCE_READ_SECONDS):
            return False
        return last["balance_paise"] - await self.spent_since(provider, last["recorded_at"]) < cost

    async def read_all(self) -> None:
        for provider in ENABLED_PROVIDERS:
            try:
                balance = await self.read(provider)
            except Exception as exc:
                logger.warning("Reading the %s balance failed: %s", provider, describe_error(exc))
                if getattr(exc, "status_code", None) in (400, 401, 403):
                    await issues.open_issue("partner-login", f"partner-login:{provider}", f"{NAMES[provider]} refuses our login "
                                            f"({describe_error(exc)}). No parcel can go with it until the login on the server is put right.", "urgent")
                continue
            if balance is not None:
                await issues.close_issue(f"partner-login:{provider}", note="The login works again")
                await self.record(provider, balance, "system", source="PARTNER")
        await self.warn()

    async def overview(self) -> List[Dict[str, Any]]:
        rows = []
        for account in ACCOUNTS:
            last, now = await self.latest(account), await self.estimate(account)
            row = {"account": account, "balance_paise": now, "recorded_at": last["recorded_at"] if last else None,
                   "source": last["source"] if last else None, "spend_per_day_paise": None, "days_left": None, "level": "unknown" if now is None else "ok"}
            if account != BANK:
                per_day = await self.spent_since(account, utcnow() - timedelta(days=SPEND_AVERAGE_DAYS)) // SPEND_AVERAGE_DAYS
                row["spend_per_day_paise"] = per_day
                if now is not None and now <= 0:
                    row.update(level="urgent", days_left=0)
                elif now is not None and per_day:
                    days = now / per_day
                    row.update(days_left=round(days, 1), level="urgent" if days < URGENT_DAYS else "low" if days < LOW_DAYS else "ok")
            rows.append(row)
        return rows

    async def warn(self) -> None:
        for row in await self.overview():
            key = f"partner-low:{row['account']}"
            if row["level"] in ("low", "urgent"):
                await issues.open_issue("partner-low", key, f"Our {NAMES[row['account']]} account has {rupees(row['balance_paise'])} left: "
                                        f"about {row['days_left']} day(s). Recharge it.", "urgent" if row["level"] == "urgent" else "warn")
            else:
                await issues.close_issue(key, note="Enough again")

    async def safety(self) -> Dict[str, Any]:
        """Money from recharges + partner balances must cover what the shops have in their wallets."""
        wallets = await ledger.all_wallets()
        owed = sum(max(w["balance_paise"], 0) for w in wallets)
        debts = -sum(min(w["balance_paise"], 0) for w in wallets)
        have = {row["account"]: row["balance_paise"] for row in await self.overview()}
        known = all(v is not None for v in have.values())
        total = sum(v or 0 for v in have.values())
        return {"shops_have_paise": owed, "shops_owe_paise": debts, "we_have_paise": total, "accounts": have, "all_known": known,
                "covered": total >= owed if known else None, "short_paise": max(owed - total, 0) if known else None}


partner_accounts = Balances()
