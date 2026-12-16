"""A shop's stores: where couriers collect. Inventory sends a store's details; we register the address with both
courier partners by ourselves, and the store can be used as soon as one of them can collect from it.

    details arrive -> VERIFYING -> registered with both -> iThink approves it, or Shiprocket has the phone verified -> READY

The partners cannot change an address, so a new address is a new row. The old one stays in use until the new one is
READY. An address the store had before is taken up again, not registered twice. Only what a person has to do goes to
staff. Switched off (admin page, Settings), details are kept and no partner is asked.
"""
import logging
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, delete, or_, select, update
from src.boutique_app.partners import PickupPartners, pickup_partners
from src.core.db import get_engine
from src.inventory_app.models import pickups as links, shops
from src.inventory_app.parcel_mapper import ParcelProblem, city_and_state, phone_10_digits, split_address
from src.inventory_app.partners import describe_error
from src.inventory_app.repository import _insert_ignoring_duplicates, _row, inventory_repository, utcnow
from src.store_app.models import store_addresses as addresses, stores
from src.store_app.registration import ITHINK_APPROVED, TRIES_BEFORE_STAFF, next_try, register, registration_on
from src.wallet_app import issues

logger = logging.getLogger(__name__)

VERIFYING, READY, RETIRED = "VERIFYING", "READY", "RETIRED"
LIVE = (VERIFYING, READY)
LINE = 80                       # Shiprocket's longest address line; there are two
BUSY = timedelta(minutes=10)    # longer than registering takes: after that the server must have stopped
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SETTING_UP = "ScaleEzy is setting up courier pickups for this address. You don't need to do anything."


class StoreError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _plain(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def same_place(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Where the courier goes and whom it calls. Capitals, commas and spaces do not make a new address."""
    return (a["phone"], a["pincode"], _plain(a["given"])) == (b["phone"], b["pincode"], _plain(b["given"]))


def details(data: Dict[str, str]) -> Dict[str, Any]:
    """What we keep of a store, checked. Anything a courier would refuse is said here, in words for the shop."""
    text = re.sub(r"\s+", " ", data["address"]).strip(" ,")
    if len(text) < 8:
        raise StoreError(400, "Type the full address: building, street and area.")
    try:
        phone = phone_10_digits(data["phone"])
    except ParcelProblem:
        raise StoreError(400, "Type a 10-digit mobile number the courier can call.") from None
    if not EMAIL.match(data["email"]) or len(data["email"]) > 254:
        raise StoreError(400, "Type a correct email address.")
    if not re.fullmatch(r"[1-9]\d{5}", data["pincode"]):
        raise StoreError(400, "Type the 6-digit PIN code.")
    try:
        city, state = city_and_state(data["pincode"])
    except ParcelProblem:
        raise StoreError(400, f"PIN code {data['pincode']} was not found. Check it.") from None
    line_1, line_2 = split_address(text, LINE)
    if len(line_2 or "") > LINE:
        raise StoreError(400, "The address is too long for a courier label. Use 150 characters or fewer, without the PIN code.")
    if not data["contact_name"] and not data["name"]:
        raise StoreError(400, "Type the name of the person the courier should ask for.")
    return {"contact_name": (data["contact_name"] or data["name"])[:100], "phone": phone, "email": data["email"], "given": text, "address": line_1,
            "address_2": line_2, "city": city, "state": state, "pincode": data["pincode"]}


def shiprocket_ready(a: Dict[str, Any]) -> bool:
    return bool(a["shiprocket_location"]) and bool(a["shiprocket_phone_verified"])


def ithink_ready(a: Dict[str, Any]) -> bool:
    return bool(a["ithink_warehouse_id"]) and (a["ithink_status"] or "").lower() == ITHINK_APPROVED


def phone_unverified(a: Dict[str, Any]) -> bool:
    return bool(a["shiprocket_location"]) and not a["shiprocket_phone_verified"]


def todo(a: Dict[str, Any]) -> Optional[str]:
    """What a person at ScaleEzy has to do for this address, if anything."""
    if a["status"] not in LIVE or a["by_hand"] or a["ask_shop"]:
        return None
    parts = []
    if a["problem"] and (a["retry_at"] is None or a["tries"] >= TRIES_BEFORE_STAFF):
        parts.append(f"A courier did not take the address. {a['problem'].rstrip('.')}.")
    if phone_unverified(a):
        parts.append(f"Verify the phone {a['phone']} in Shiprocket's panel (pickup address '{a['shiprocket_location']}'), then press Phone is verified.")
    return " ".join(parts) or None


class StoreService:
    def __init__(self, partners: Optional[PickupPartners] = None):
        self.partners = partners or pickup_partners

    # ================= Reading =================

    @staticmethod
    async def _address(conn, address_id: int) -> Optional[Dict[str, Any]]:
        return _row((await conn.execute(select(addresses).where(addresses.c.id == address_id))).first())

    @staticmethod
    async def _of_store(conn, client_id: str, location_id: str) -> List[Dict[str, Any]]:
        """Every address this store has had, newest first."""
        return [_row(r) for r in await conn.execute(select(addresses).where(and_(
            addresses.c.client_id == client_id, addresses.c.location_id == location_id)).order_by(addresses.c.id.desc()))]

    @staticmethod
    def _link(client_id: str, location_id: str):
        return and_(links.c.client_id == client_id, links.c.location_id == location_id)

    @staticmethod
    def _view(location_id: str, name: Optional[str], link: Optional[Dict[str, Any]], live: List[Dict[str, Any]]) -> Dict[str, Any]:
        ready = bool(link and (link["shiprocket_location"] or link["ithink_warehouse_id"]))
        coming = next((a for a in live if a["status"] == VERIFYING), None)
        asked = coming["ask_shop"] if coming else None
        if ready:
            message = None if not coming else (
                f"The new address needs a correction: {asked}" if asked else "The new address is being set up.") + " Couriers collect from the old address until then."
            return {"location_id": location_id, "name": name, "status": "READY", "message": message, "changing": bool(coming)}
        return {"location_id": location_id, "name": name, "status": "ACTION_NEEDED" if asked else "IN_PROGRESS", "message": asked or SETTING_UP,
                "changing": False}

    async def list_stores(self, client_id: str, location_id: Optional[str] = None) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            known = [_row(r) for r in await conn.execute(select(stores).where(stores.c.client_id == client_id).order_by(stores.c.created_at, stores.c.location_id))]
            linked = {r["location_id"]: r for r in (_row(x) for x in await conn.execute(select(links).where(links.c.client_id == client_id).order_by(links.c.id)))}
            live: Dict[str, List[Dict[str, Any]]] = {}
            for a in (_row(r) for r in await conn.execute(select(addresses).where(and_(
                    addresses.c.client_id == client_id, addresses.c.status.in_(LIVE))).order_by(addresses.c.id.desc()))):
                live.setdefault(a["location_id"], []).append(a)
        names = {s["location_id"]: s["name"] for s in known if not s["closed"]}
        closed = {s["location_id"] for s in known if s["closed"]}
        names.update({k: r["name"] for k, r in linked.items() if k not in names and k not in closed})  # linked by hand, never sent
        return [self._view(k, name, linked.get(k), live.get(k, [])) for k, name in names.items() if location_id in (None, k)]

    # ================= Inventory's side =================

    async def _lock(self, conn, client_id: str, location_id: str, **values: Any) -> None:
        """This store's row, held until the end: two changes of one store happen one after the other."""
        now = utcnow()
        await conn.execute(_insert_ignoring_duplicates(conn, stores, {
            "client_id": client_id, "location_id": location_id, "closed": False, "created_at": now, "updated_at": now}, ["client_id", "location_id"]))
        await conn.execute(update(stores).where(and_(stores.c.client_id == client_id, stores.c.location_id == location_id)).values(updated_at=now, **values))

    @staticmethod
    async def _set(conn, address_id: int, **values: Any) -> None:
        await conn.execute(update(addresses).where(addresses.c.id == address_id).values(updated_at=utcnow(), **values))

    async def put(self, client_id: str, location_id: str, data: Dict[str, str]) -> Tuple[Dict[str, Any], Optional[int]]:
        """(the store as the shop sees it, the address to register now). The same details again change nothing."""
        new, now = details(data), utcnow()
        who = {k: new[k] for k in ("contact_name", "email")}
        async with get_engine().begin() as conn:
            await inventory_repository.ensure_shop(conn, client_id)
            await self._lock(conn, client_id, location_id, name=data["name"][:200] or None, closed=False)
            every = await self._of_store(conn, client_id, location_id)
            coming = next((a for a in every if a["status"] == VERIFYING), None)
            current = next((a for a in every if a["status"] == READY), None)
            newest = coming or current
            if newest and same_place(newest, new):
                changed = any(newest[k] != v for k, v in who.items())
                again = changed and newest["status"] == VERIFYING and bool(newest["ask_shop"] or newest["problem"])
                if changed:  # a name or an email registers nothing, unless it may be what a partner refused
                    await self._set(conn, newest["id"], **who, **({"ask_shop": None, "problem": None, "tries": 0, "retry_at": None} if again else {}))
                use = newest["id"]
            else:
                before = next((a for a in every if a["status"] != VERIFYING and same_place(a, new)
                               and (a["shiprocket_location"] or a["ithink_warehouse_id"])), None)
                link = _row((await conn.execute(select(links).where(self._link(client_id, location_id)))).first())
                untouched = coming and not coming["tries"] and not coming["busy_until"]
                if coming and (before or not untouched):
                    await self._set(conn, coming["id"], status=RETIRED, retired_at=now)
                if before:  # it moved back: the partners have this address already
                    if before["status"] == RETIRED:
                        await self._set(conn, before["id"], **who, status=VERIFYING, retired_at=None, ask_shop=None)
                    use = before["id"]
                elif untouched:
                    await self._set(conn, coming["id"], **new)
                    use = coming["id"]
                else:
                    by_hand = not every and link is not None and link["postcode"] == new["pincode"]
                    values = dict(client_id=client_id, location_id=location_id, **new, status=VERIFYING, by_hand=False, shiprocket_phone_verified=False,
                                  tries=0, created_at=now, updated_at=now)
                    if by_hand:  # staff linked it before we had its details: it is in use, so it is not registered again
                        values.update(self._from_link(link, now))
                    use = (await conn.execute(addresses.insert().values(**values))).inserted_primary_key[0]
        await self.settle(use)
        rows = await self.list_stores(client_id, location_id)  # none: it was closed at this very moment
        view = rows[0] if rows else self._view(location_id, data["name"][:200] or None, None, [])
        return view, use if await registration_on() else None

    @staticmethod
    def _from_link(link: Dict[str, Any], now) -> Dict[str, Any]:
        return {"status": READY, "ready_at": now, "by_hand": True, "tries": 1, "problem": None, "ask_shop": None, "retry_at": None,
                "shiprocket_location": link["shiprocket_location"], "shiprocket_phone_verified": bool(link["shiprocket_location"]),
                "ithink_warehouse_id": link["ithink_warehouse_id"], "ithink_status": ITHINK_APPROVED if link["ithink_warehouse_id"] else None}

    async def close(self, client_id: str, location_id: str) -> Dict[str, Any]:
        """The shop closed this store. The partners keep their copy; nothing here uses it any more."""
        async with get_engine().begin() as conn:
            await self._lock(conn, client_id, location_id, closed=True)
            await conn.execute(update(addresses).where(and_(addresses.c.client_id == client_id, addresses.c.location_id == location_id,
                                                            addresses.c.status.in_(LIVE))).values(status=RETIRED, retired_at=utcnow(), updated_at=utcnow()))
            await conn.execute(delete(links).where(self._link(client_id, location_id)))
        await issues.close_issue(f"store-setup:{client_id}:{location_id}", note="The store was closed")
        return {"location_id": location_id, "closed": True}

    async def linked_by_hand(self, client_id: str, location_id: str) -> None:
        """Staff linked the store themselves: that is now its address, and nothing more is registered for it."""
        async with get_engine().begin() as conn:
            every = await self._of_store(conn, client_id, location_id)
            newest = next((a for a in every if a["status"] in LIVE), None)
            if newest is None:
                return
            await self._lock(conn, client_id, location_id)
            link = _row((await conn.execute(select(links).where(self._link(client_id, location_id)))).first())
            await self._set(conn, newest["id"], **self._from_link(link, utcnow()))
            await self._retire_others(conn, newest)
        await self._tell(newest["id"])

    # ================= The partners =================

    async def _retire_others(self, conn, a: Dict[str, Any]) -> None:
        await conn.execute(update(addresses).where(and_(
            addresses.c.client_id == a["client_id"], addresses.c.location_id == a["location_id"], addresses.c.status == READY, addresses.c.id != a["id"],
        )).values(status=RETIRED, retired_at=utcnow(), updated_at=utcnow()))

    async def start(self, address_id: int) -> None:
        """After a store's details arrived: only an address nobody was asked about yet."""
        await self.register(address_id, first=True)

    async def register(self, address_id: int, ithink_ids: Optional[Tuple[int, int]] = None, asked: bool = False, first: bool = False) -> None:
        """Add the address to the partners that do not have it. Never raises. `asked`: staff pressed try again."""
        if not await registration_on():
            return
        now = utcnow()
        async with get_engine().begin() as conn:  # one at a time
            claimed = await conn.execute(update(addresses).where(and_(
                addresses.c.id == address_id, addresses.c.status.in_(LIVE), addresses.c.ask_shop.is_(None),
                or_(addresses.c.busy_until.is_(None), addresses.c.busy_until < now), *([] if asked else [addresses.c.by_hand.is_(False)]), *([addresses.c.tries == 0] if first else []),
            )).values(busy_until=now + BUSY, tries=addresses.c.tries + 1))
            if not claimed.rowcount:
                return
            a = await self._address(conn, address_id)
            store = _row((await conn.execute(select(stores.c.name, shops.c.name.label("shop")).join(shops, shops.c.client_id == stores.c.client_id).where(
                and_(stores.c.client_id == a["client_id"], stores.c.location_id == a["location_id"])))).first()) or {}

        async def save(values: Dict[str, Any]) -> None:
            async with get_engine().begin() as conn:
                await self._set(conn, address_id, **values)
        problem, again = "It stopped unexpectedly", True
        try:
            name = " ".join(x for x in (store.get("shop"), store.get("name")) if x) or a["contact_name"]
            problem, again = await register(self.partners, a, f"S{address_id}", name, save, ithink_ids, tried_before=a["tries"] > 1)
        except Exception as exc:
            logger.exception("Registering store address %s failed", address_id)
            problem = describe_error(exc)
        await save({"problem": problem, "retry_at": next_try(a["tries"]) if again else None, "busy_until": None})
        await self.settle(address_id)

    async def settle(self, address_id: int) -> None:
        """Usable once a partner can collect from it: booking's link then points here and the old address retires."""
        async with get_engine().begin() as conn:
            a = await self._address(conn, address_id)
            await self._lock(conn, a["client_id"], a["location_id"])
            a = await self._address(conn, address_id)
            if a["status"] in LIVE and (shiprocket_ready(a) or ithink_ready(a)):
                if a["status"] == VERIFYING:
                    await self._set(conn, address_id, status=READY, ready_at=utcnow())
                await self._retire_others(conn, a)
                name = (await conn.execute(select(stores.c.name).where(and_(stores.c.client_id == a["client_id"], stores.c.location_id == a["location_id"])))).scalar()
                link = {"name": name, "postcode": a["pincode"], "shiprocket_location": a["shiprocket_location"] if shiprocket_ready(a) else None,
                        "ithink_warehouse_id": a["ithink_warehouse_id"] if ithink_ready(a) else None, "updated_at": utcnow()}
                where = self._link(a["client_id"], a["location_id"])
                if not (await conn.execute(update(links).where(where).values(**link))).rowcount:
                    await conn.execute(links.insert().values(client_id=a["client_id"], location_id=a["location_id"], **link))
        await self._tell(address_id)

    async def _tell(self, address_id: int) -> None:
        """One line for staff per store, only while a person has something to do."""
        async with get_engine().connect() as conn:
            a = await self._address(conn, address_id)
            live = [x for x in await self._of_store(conn, a["client_id"], a["location_id"]) if x["status"] in LIVE]
            name = (await conn.execute(select(shops.c.name).where(shops.c.client_id == a["client_id"]))).scalar() or a["client_id"]
            store = (await conn.execute(select(stores.c.name).where(and_(stores.c.client_id == a["client_id"], stores.c.location_id == a["location_id"])))).scalar()
        what = " ".join(filter(None, (todo(x) for x in live)))
        key = f"store-setup:{a['client_id']}:{a['location_id']}"
        if what:
            await issues.open_issue("store-setup", key, f"{name}, {store or a['location_id']}: {what}")
        else:
            await issues.close_issue(key, note="Nothing left to do")

    async def check(self, a: Dict[str, Any], verified: Optional[set] = None) -> bool:
        """Has iThink approved it, has the phone been verified? Whether anything changed."""
        values: Dict[str, Any] = {}
        if a["ithink_warehouse_id"] and not ithink_ready(a):
            status = await self.partners.ithink_status(a["ithink_warehouse_id"])
            values.update(ithink_status=status or a["ithink_status"], ithink_checked_at=utcnow())
        if phone_unverified(a):
            verified = verified if verified is not None else await self.partners.shiprocket_verified()
            if a["shiprocket_location"].lower() in verified:
                values["shiprocket_phone_verified"] = True
        if not values:
            return False
        async with get_engine().begin() as conn:
            await self._set(conn, a["id"], **values)
        after = {**a, **values}
        if shiprocket_ready(after) == shiprocket_ready(a) and ithink_ready(after) == ithink_ready(a):
            return False
        await self.settle(a["id"])
        return True

    async def work(self) -> int:
        """The background round: register what is new or could not be reached, ask about what waits. How many changed."""
        if not await registration_on():
            return 0
        now, changed, verified = utcnow(), 0, None
        async with get_engine().connect() as conn:
            rows = [_row(r) for r in await conn.execute(select(addresses).where(and_(
                addresses.c.status.in_(LIVE), addresses.c.by_hand.is_(False), addresses.c.ask_shop.is_(None))).order_by(addresses.c.id))]
        for a in rows:
            try:
                if a["busy_until"] and a["busy_until"] > now:
                    continue
                cut_off = a["busy_until"] is not None  # the server stopped while registering it
                if not a["tries"] or cut_off or (a["retry_at"] and a["retry_at"] <= now):
                    await self.register(a["id"])
                    changed += 1
                    continue
                if phone_unverified(a) and verified is None:
                    verified = await self.partners.shiprocket_verified()
                changed += await self.check(a, verified)
            except Exception as exc:  # one store must not stop the rest
                logger.warning("Store address %s could not be checked: %s", a["id"], describe_error(exc))
        return changed

    # ================= Staff =================

    async def staff_list(self, show: str = "todo") -> List[Dict[str, Any]]:
        query = select(addresses, stores.c.name.label("name"), shops.c.name.label("shop_name")).join(stores, and_(
            stores.c.client_id == addresses.c.client_id, stores.c.location_id == addresses.c.location_id)).join(
            shops, shops.c.client_id == addresses.c.client_id, isouter=True).where(addresses.c.status.in_(LIVE)).order_by(addresses.c.id.desc())
        async with get_engine().connect() as conn:
            rows = [self._staff_view(_row(r)) for r in await conn.execute(query)]
        wanted = {"todo": lambda r: r["todo"], "waiting": lambda r: r["status"] == VERIFYING and not r["todo"], "ready": lambda r: r["status"] == READY}.get(show)
        return [r for r in rows if wanted is None or wanted(r)]

    @staticmethod
    def _staff_view(a: Dict[str, Any]) -> Dict[str, Any]:
        sr, it = a["shiprocket_location"], a["ithink_warehouse_id"]
        return {**a, "todo": todo(a), "phone_unverified": phone_unverified(a), "can_retry": not (sr and it) and not a["by_hand"] and not a["ask_shop"],
                "partners": {
                    "shiprocket": {"ready": shiprocket_ready(a), "reference": sr, "detail": "The phone is not verified yet" if phone_unverified(a) else None if sr else "Not registered"},
                    "ithink": {"ready": ithink_ready(a), "reference": str(it) if it else None,
                               "detail": "Waiting for iThink's approval" if it and not ithink_ready(a) else None if it else "Not registered"}}}

    async def _live(self, address_id: int) -> Dict[str, Any]:
        async with get_engine().connect() as conn:
            a = await self._address(conn, address_id)
        if a is None or a["status"] not in LIVE:
            raise StoreError(404, "This address is not in use any more. Refresh the page.")
        return a

    async def staff_get(self, address_id: int) -> Dict[str, Any]:
        await self._live(address_id)
        return next(r for r in await self.staff_list("all") if r["id"] == address_id)

    async def retry(self, address_id: int, ithink_ids: Optional[Tuple[int, int]]) -> Dict[str, Any]:
        a = await self._live(address_id)
        if not await registration_on():
            raise StoreError(409, "Registering addresses is switched off. An owner can switch it on in Settings.")
        if a["ask_shop"]:
            raise StoreError(409, "The shop was asked to correct this address. It goes on by itself once they have.")
        await self.register(address_id, ithink_ids, asked=True)
        return await self.staff_get(address_id)

    async def refresh(self, address_id: int) -> Dict[str, Any]:
        a = await self._live(address_id)
        if not await registration_on():
            raise StoreError(409, "Registering addresses is switched off. An owner can switch it on in Settings.")
        try:
            await self.check(a)
        except Exception as exc:
            raise StoreError(502, f"The courier could not be asked: {describe_error(exc)}") from exc
        return await self.staff_get(address_id)

    async def phone_is_verified(self, address_id: int) -> Dict[str, Any]:
        if not phone_unverified(await self._live(address_id)):
            raise StoreError(409, "There is no phone to verify for this address.")
        async with get_engine().begin() as conn:
            await self._set(conn, address_id, shiprocket_phone_verified=True)
        await self.settle(address_id)
        return await self.staff_get(address_id)

    async def ask_the_shop(self, address_id: int, reason: str) -> Dict[str, Any]:
        """Only the shop can correct its address or phone: it reads the reason, and its correction starts over."""
        if (await self._live(address_id))["status"] != VERIFYING:
            raise StoreError(409, "This address is in use already.")
        async with get_engine().begin() as conn:
            await self._set(conn, address_id, ask_shop=reason.strip(), retry_at=None)
        await self._tell(address_id)
        return await self.staff_get(address_id)


store_service = StoreService()
