"""Registering a pickup address with both courier partners (free), for a shop's store and for a boutique alike.

A partner cannot change an address it has, so nothing here is sent twice on purpose: each partner's answer is
saved at once, and an address Shiprocket has under our own name from an earlier, cut-off try is taken over.
"""
import asyncio
import re
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple
import httpx
from src.config.boutique_config import PICKUP_NAME_PREFIX
from src.inventory_app.partners import describe_error
from src.inventory_app.repository import utcnow
from src.ithink_app.ithink_client import IThinkCredentialsError, IThinkUnavailableError
from src.pincode_app.services import postal_code_service
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketCredentialsError
from src.shiprocket_app.shiprocket_client import ShiprocketUnavailableError

SHIPROCKET_NAME_MAX = 36
ITHINK_APPROVED, ITHINK_PENDING = "approved", "pending"
FIRST_RETRY = timedelta(minutes=15)
TRIES_BEFORE_STAFF = 4   # a partner that is down is asked again by ourselves; after this many tries staff are told
MAX_TRIES = 8
# The partner could not be asked: worth trying again. Anything else is a refusal a person has to look at.
NOT_REACHED = (ShiprocketUnavailableError, IThinkUnavailableError, ShiprocketCredentialsError, IThinkCredentialsError,
               asyncio.TimeoutError, httpx.HTTPError)

Save = Callable[[Dict[str, Any]], Awaitable[None]]


async def registration_on() -> bool:
    """Addresses are registered by themselves only when an owner switched it on (admin page, Settings). Off by default."""
    from src.wallet_app import rules  # its tables, not at import time
    return bool((await rules.current())["store_registration"])


def no_free_name(pickup_id: Any) -> ValueError:
    return ValueError(f"No free Shiprocket name for pickup {pickup_id}")


def shiprocket_base(pickup_id: Any, name: str) -> str:
    """'SCZ-12 Lakshmi Boutique', at most 36 characters."""
    return f"{PICKUP_NAME_PREFIX}-{pickup_id} {name}".strip()[:SHIPROCKET_NAME_MAX].rstrip()


def shiprocket_name(pickup_id: Any, name: str, taken: Set[str]) -> str:
    """Not a name the account already has (another environment on the same account could have used the same number)."""
    base = shiprocket_base(pickup_id, name)
    if base.lower() not in taken:
        return base
    for n in range(2, 100):
        suffix = f"-{n}"
        other = f"{base[:SHIPROCKET_NAME_MAX - len(suffix)].rstrip()}{suffix}"
        if other.lower() not in taken:
            return other
    raise no_free_name(pickup_id)


def ithink_company(pickup_id: Any, name: str) -> str:
    tag = f" ({PICKUP_NAME_PREFIX}-{pickup_id})"
    return f"{name[:100 - len(tag)]}{tag}"


def other_names(pincode: str) -> List[str]:
    """What else a PIN code's town is called. Districts were renamed and split (Vijayawada's is now "NTR"), and the
    partners' lists of cities still have the town: the postal division and the block carry its name."""
    found = postal_code_service.get_internal_details(pincode) or {}
    names = [office.get("division") for office in found.get("post_offices") or []] + [found.get("block"), *(found.get("districts") or [])]
    names = [re.sub(r"\(.*?\)|\b(division|city|gpo|urban|rural|metro|north|south|east|west|central)\b|-.*$", " ", n or "", flags=re.IGNORECASE) for n in names]
    return list(dict.fromkeys(n for n in (re.sub(r"\s+", " ", x).strip() for x in names) if n))


async def register(partners: Any, pickup: Dict[str, Any], number: Any, name: str, save: Save, ithink_ids: Optional[Tuple[int, int]] = None,
                   tried_before: bool = False) -> Tuple[Optional[str], bool]:
    """Add the address to each partner that does not have it. (what went wrong, whether asking again may help)."""
    problems, again = [], False
    if not pickup.get("shiprocket_location"):
        try:
            taken, base = await partners.shiprocket_names(), shiprocket_base(number, name)
            if tried_before and base.lower() in taken:  # our last try arrived, its answer did not
                values = {"shiprocket_location": base, "shiprocket_phone_verified": base.lower() in await partners.shiprocket_verified()}
            else:
                answer = await partners.add_shiprocket(shiprocket_name(number, name, taken), pickup)
                values = {"shiprocket_location": answer["pickup_location"][:SHIPROCKET_NAME_MAX], "shiprocket_phone_verified": answer["phone_verified"]}
            await save(values)
        except Exception as exc:
            problems.append(f"Shiprocket: {describe_error(exc)}")
            again = again or isinstance(exc, NOT_REACHED)
    if not pickup.get("ithink_warehouse_id"):
        try:
            ids = ithink_ids or await partners.ithink_ids(pickup["state"], pickup["city"], other_names(pickup["pincode"]))
            warehouse_id = await partners.add_ithink(ithink_company(number, name), pickup, *ids)
            await save({"ithink_warehouse_id": warehouse_id, "ithink_status": ITHINK_PENDING, "ithink_checked_at": utcnow()})
        except Exception as exc:
            problems.append(f"iThink: {describe_error(exc)}")
            again = again or isinstance(exc, NOT_REACHED)
    return "; ".join(problems) or None, again


def next_try(tries: int) -> Optional[datetime]:
    """15 minutes, then 30, 60 ... after a try that did not reach a partner. None: given up, staff press 'try again'."""
    return utcnow() + FIRST_RETRY * 2 ** (tries - 1) if tries < MAX_TRIES else None
