"""Boutiques' pickup addresses: the boutique proposes, Scaleezy approves, we register.
With address registration switched on (Settings), a complete address needs no approval: it goes straight to VERIFYING and is registered
by itself, like a shop's store (src/store_app). Staff then see only what a partner refused.

    boutique adds an address ─► PENDING_APPROVAL ─► staff reject ─► REJECTED (edit = ask again)
                                      │
                                staff approve: registered with every partner (free)
                                      ▼
                                  VERIFYING ─► a partner can collect from it ─► READY

A READY or VERIFYING pickup is never edited where it stands: the partners cannot change a pickup,
so a new address or phone becomes a new version (replaces_id) that goes through the same steps,
while the old one keeps working. When the new one is READY the old one retires and the new one
takes its place (and its default). Removing a pickup retires it; the partners keep their copy,
which nothing here uses again.
"""
import logging
from typing import Any, Dict, List, Optional, Set
from src.boutique_app.partners import PickupPartners, pickup_partners
from src.boutique_app.repository import BoutiqueRepository
from src.boutique_app.schemas import (
    ADDRESS_FIELDS, LOCATION_FIELDS, PENDING_APPROVAL, READY, REJECTED, RETIRED, VERIFYING,
    ImportIn, PickupEdit, PickupIn,
)
from src.inventory_app.partners import describe_error
from src.inventory_app.repository import utcnow
from src.store_app.registration import ITHINK_APPROVED, ITHINK_PENDING, next_try, register, registration_on

logger = logging.getLogger(__name__)

REGISTERED = (VERIFYING, READY)
AUTOMATIC = "automatic"  # `reviewed_by` of an address nobody had to approve


class PickupError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def shiprocket_ready(p: Dict[str, Any]) -> bool:
    return bool(p.get("shiprocket_location"))


def ithink_ready(p: Dict[str, Any]) -> bool:
    return bool(p.get("ithink_warehouse_id")) and (p.get("ithink_status") or "").lower() == ITHINK_APPROVED


def partner_states(p: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Staff only: each partner's side of a pickup."""
    shiprocket = {"ready": shiprocket_ready(p), "reference": p.get("shiprocket_location"), "detail": None}
    if shiprocket["ready"] and not p.get("shiprocket_phone_verified"):
        shiprocket["detail"] = "Phone not verified in Shiprocket: a booking may be refused until it is"
    ithink = {"ready": ithink_ready(p),
              "reference": str(p["ithink_warehouse_id"]) if p.get("ithink_warehouse_id") else None,
              "detail": "Waiting for iThink's approval" if p.get("ithink_warehouse_id") and not ithink_ready(p) else None}
    return {"shiprocket": shiprocket, "ithink": ithink}


def has_partner(p: Dict[str, Any]) -> bool:
    """A partner has this address already, and it cannot be changed there."""
    return bool(p.get("shiprocket_location") or p.get("ithink_warehouse_id"))


def _clean(values: Dict[str, Any]) -> Dict[str, Any]:
    """Blank optional text is stored as nothing."""
    return {k: (v.strip() or None) if isinstance(v, str) and k in ("label", "address_2") else
            (v.strip() if isinstance(v, str) else v) for k, v in values.items()}


class BoutiqueService:
    def __init__(self, repository: Optional[BoutiqueRepository] = None, partners: Optional[PickupPartners] = None):
        self.repository = repository or BoutiqueRepository()
        self.partners = partners or pickup_partners

    # ================= The boutique's side (through the CRM) =================

    async def set_boutique(self, boutique_id: str, name: str) -> Dict[str, Any]:
        return await self.repository.upsert_boutique(boutique_id, name.strip())

    async def _boutique(self, boutique_id: str) -> Dict[str, Any]:
        boutique = await self.repository.get_boutique(boutique_id)
        if boutique is None:
            raise PickupError(404, f"Unknown boutique '{boutique_id}': register it first (PUT /boutiques/{{id}})")
        return boutique

    async def _own(self, boutique_id: str, pickup_id: int) -> Dict[str, Any]:
        """The pickup, only if it is this boutique's: another boutique's is 'not found', never shown."""
        pickup = await self.repository.get_pickup(pickup_id)
        if pickup is None or pickup["boutique_id"] != boutique_id:
            raise PickupError(404, "No such pickup address for this boutique")
        return pickup

    async def list_pickups(self, boutique_id: str, include_retired: bool = False) -> List[Dict[str, Any]]:
        await self._boutique(boutique_id)
        return await self.repository.list_pickups(boutique_id, exclude=None if include_retired else [RETIRED])

    async def add_pickup(self, boutique_id: str, data: PickupIn) -> Dict[str, Any]:
        await self._boutique(boutique_id)
        return await self.repository.insert_pickup({
            "boutique_id": boutique_id, **_clean(data.model_dump()), **await self._new(), "is_default": False})

    @staticmethod
    async def _new() -> Dict[str, Any]:
        """Where a new or corrected address starts: waiting for staff, or registered by itself."""
        values = {"reject_reason": None, "problem": None, "tries": 0, "retry_at": None, "busy_until": None}
        if await registration_on():
            return {**values, "status": VERIFYING, "reviewed_by": AUTOMATIC, "reviewed_at": utcnow()}
        return {**values, "status": PENDING_APPROVAL, "reviewed_by": None, "reviewed_at": None}

    async def start(self, pickup: Dict[str, Any]) -> None:
        """After an address arrived: register it, when that happens by itself and nobody was asked yet."""
        if await registration_on() and pickup["status"] == VERIFYING and not pickup["tries"]:
            try:
                await self._register(pickup, None, None)
            except Exception:
                logger.exception("Registering pickup %s failed", pickup["id"])

    async def edit_pickup(self, boutique_id: str, pickup_id: int, edit: PickupEdit) -> Dict[str, Any]:
        """The pickup as it now stands, or the new version waiting for approval."""
        pickup = await self._own(boutique_id, pickup_id)
        changes = _clean(edit.model_dump(exclude_unset=True))
        required = [k for k, v in changes.items() if v is None and k not in ("label", "address_2")]
        if required:
            raise PickupError(422, f"Cannot be empty: {', '.join(required)}")
        if pickup["status"] == RETIRED:
            raise PickupError(409, "This pickup address was removed or replaced: edit the current one")
        if pickup["status"] in (PENDING_APPROVAL, REJECTED) and not has_partner(pickup):
            # Not registered anywhere yet: change it and start again.
            return await self.repository.update_pickup(pickup_id, {**changes, **await self._new()})
        moved = any(field in changes and (changes[field] or None) != (pickup[field] or None) for field in LOCATION_FIELDS)
        if not moved:
            # Its name, contact or email: no new approval or registration needed.
            return await self.repository.update_pickup(pickup_id, {**changes, **((await self._new()) if pickup["status"] == REJECTED else {})})
        version = {field: pickup[field] for field in ADDRESS_FIELDS}
        version.update(changes)
        waiting = await self.repository.pending_replacement(pickup_id)
        if waiting is not None and not has_partner(waiting) and not waiting["busy_until"]:
            return await self.repository.update_pickup(waiting["id"], {**version, **await self._new()})
        if waiting is not None:  # a partner has that address already and cannot change it
            await self.repository.retire([waiting["id"]])
        return await self.repository.insert_pickup({
            "boutique_id": boutique_id, **version, **await self._new(), "is_default": False, "replaces_id": pickup_id})

    async def remove_pickup(self, boutique_id: str, pickup_id: int) -> None:
        pickup = await self._own(boutique_id, pickup_id)
        waiting = await self.repository.pending_replacement(pickup_id)
        await self.repository.retire([pickup["id"], waiting["id"] if waiting else None])

    async def set_default(self, boutique_id: str, pickup_id: int) -> Dict[str, Any]:
        pickup = await self._own(boutique_id, pickup_id)
        if pickup["status"] != READY:
            raise PickupError(409, "Only a ready pickup address can be the default")
        await self.repository.make_default(boutique_id, pickup_id)
        return await self.repository.get_pickup(pickup_id)

    async def booking_pickup(self, boutique_id: str, pickup_id: Optional[int] = None) -> Dict[str, Any]:
        """The partners' IDs a booking needs, for one of this boutique's READY pickups (its default
        when none is named). Only the partners that can collect from it are given."""
        if pickup_id is None:
            ready = await self.repository.list_pickups(boutique_id, statuses=[READY])
            pickup = next((p for p in ready if p["is_default"]), None)
            if pickup is None:
                raise PickupError(409, "This boutique has no default pickup address that is ready")
        else:
            pickup = await self._own(boutique_id, pickup_id)
            if pickup["status"] != READY:
                raise PickupError(409, "This pickup address is not ready for couriers yet")
        return {"pickup_id": pickup["id"], "postcode": pickup["pincode"],
                "shiprocket_location": pickup["shiprocket_location"] if shiprocket_ready(pickup) else None,
                "ithink_warehouse_id": pickup["ithink_warehouse_id"] if ithink_ready(pickup) else None}

    # ================= Scaleezy staff =================

    async def staff_list(self, status: Optional[str] = None, boutique_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return await self.repository.list_pickups(boutique_id, statuses=[status] if status else None)

    async def staff_get(self, pickup_id: int) -> Dict[str, Any]:
        pickup = await self.repository.get_pickup(pickup_id)
        if pickup is None:
            raise PickupError(404, "No such pickup address")
        return pickup

    async def approve(self, pickup_id: int, by: str, ithink_state_id: Optional[int] = None,
                      ithink_city_id: Optional[int] = None) -> Dict[str, Any]:
        pickup = await self.staff_get(pickup_id)
        if pickup["status"] != PENDING_APPROVAL:
            raise PickupError(409, f"Only an address waiting for approval can be approved (this one is {pickup['status']})")
        pickup = await self.repository.update_pickup(pickup_id, {
            "status": VERIFYING, "reviewed_by": by, "reviewed_at": utcnow(), "reject_reason": None})
        return await self._register(pickup, ithink_state_id, ithink_city_id)

    async def reject(self, pickup_id: int, by: str, reason: str) -> Dict[str, Any]:
        pickup = await self.staff_get(pickup_id)
        if pickup["status"] not in (PENDING_APPROVAL, VERIFYING):
            raise PickupError(409, f"Only an address that is not in use yet can be rejected (this one is {pickup['status']})")
        return await self.repository.update_pickup(pickup_id, {
            "status": REJECTED, "reject_reason": reason.strip(), "reviewed_by": by, "reviewed_at": utcnow()})

    async def retry(self, pickup_id: int, ithink_state_id: Optional[int] = None,
                    ithink_city_id: Optional[int] = None) -> Dict[str, Any]:
        """Register with the partners it is not registered with yet (after fixing a problem)."""
        pickup = await self.staff_get(pickup_id)
        if pickup["status"] not in REGISTERED:
            raise PickupError(409, "Only an approved address is registered with the partners")
        return await self._register(pickup, ithink_state_id, ithink_city_id)

    async def refresh(self, pickup_id: int) -> Dict[str, Any]:
        """Ask iThink whether its warehouse is approved now."""
        pickup = await self.staff_get(pickup_id)
        if pickup["status"] not in REGISTERED:
            raise PickupError(409, "Only an approved address is registered with the partners")
        return await self._check_ithink(pickup)

    async def refresh_waiting(self) -> int:
        """The background loop: register what could not be registered yet (when that happens by itself), and ask about
        every pickup waiting for a partner. How many changed."""
        changed = 0
        if await registration_on():
            changed += await self._register_waiting()
        for pickup in await self.repository.list_pickups(statuses=list(REGISTERED)):
            if pickup.get("ithink_warehouse_id") and not ithink_ready(pickup):
                try:
                    after = await self._check_ithink(pickup)
                except Exception as exc:  # one pickup must not stop the rest
                    logger.warning("iThink check for pickup %s failed: %s", pickup["id"], describe_error(exc))
                    continue
                changed += after["status"] != pickup["status"] or ithink_ready(after)
        return changed

    async def _register_waiting(self) -> int:
        now, changed = utcnow(), 0
        for pickup in await self.repository.list_pickups(statuses=[PENDING_APPROVAL, VERIFYING]):
            if pickup["busy_until"] and pickup["busy_until"] > now:
                continue
            new = pickup["status"] == PENDING_APPROVAL  # it came while this was off
            cut_off = pickup["busy_until"] is not None
            if new:
                pickup = await self.repository.update_pickup(pickup["id"], await self._new())
            untried = not has_partner(pickup) and not pickup["tries"] and not pickup["problem"]
            if new or cut_off or untried or (pickup["retry_at"] and pickup["retry_at"] <= now):
                try:
                    await self._register(pickup, None, None)
                    changed += 1
                except Exception:  # one pickup must not stop the rest
                    logger.exception("Registering pickup %s failed", pickup["id"])
        return changed

    async def import_pickup(self, boutique_id: str, data: ImportIn) -> Dict[str, Any]:
        """A pickup the CRM registered with the partners itself, before this record existed."""
        await self.repository.upsert_boutique(boutique_id, data.boutique_name.strip())
        address = _clean(data.model_dump(include=set(ADDRESS_FIELDS)))
        pickup = await self.repository.insert_pickup({
            "boutique_id": boutique_id, **address, "status": VERIFYING, "is_default": False,
            "reviewed_by": data.by, "reviewed_at": utcnow(),
            "shiprocket_location": data.shiprocket_location or None,
            "shiprocket_phone_verified": data.shiprocket_phone_verified,
            "ithink_warehouse_id": data.ithink_warehouse_id,
            "ithink_status": (data.ithink_status or ITHINK_PENDING) if data.ithink_warehouse_id else None})
        pickup = await self._settle(pickup)
        if data.is_default and pickup["status"] == READY:
            await self.repository.make_default(boutique_id, pickup["id"])
            pickup = await self.repository.get_pickup(pickup["id"])
        return pickup

    # ================= Partners =================

    async def _register(self, pickup: Dict[str, Any], ithink_state_id: Optional[int],
                        ithink_city_id: Optional[int]) -> Dict[str, Any]:
        """Add the pickup to each partner it is not with yet. A partner refusing is noted in
        `problem` (for staff to fix and retry); the others go ahead."""
        tries = await self.repository.claim(pickup["id"])
        if tries is None:
            return await self.repository.get_pickup(pickup["id"])  # it is being registered right now

        async def save(values: Dict[str, Any]) -> None:
            await self.repository.update_pickup(pickup["id"], values)
        pickup = await self.repository.get_pickup(pickup["id"])
        ids = (ithink_state_id, ithink_city_id) if ithink_state_id and ithink_city_id else None
        problem, again = await register(self.partners, pickup, pickup["id"], pickup.get("boutique_name") or pickup["boutique_id"], save, ids,
                                        tried_before=tries > 1)
        pickup = await self.repository.update_pickup(pickup["id"], {
            "problem": problem, "busy_until": None, "retry_at": next_try(tries) if again and await registration_on() else None})
        return await self._settle(pickup)

    async def _check_ithink(self, pickup: Dict[str, Any]) -> Dict[str, Any]:
        if not pickup.get("ithink_warehouse_id") or ithink_ready(pickup):
            return pickup
        status = await self.partners.ithink_status(pickup["ithink_warehouse_id"])
        pickup = await self.repository.update_pickup(pickup["id"], {
            "ithink_status": status or pickup.get("ithink_status"), "ithink_checked_at": utcnow()})
        return await self._settle(pickup)

    async def _settle(self, pickup: Dict[str, Any]) -> Dict[str, Any]:
        """VERIFYING → READY once any partner can collect from it. A new version then replaces
        the old one; a boutique's first ready pickup becomes its default."""
        if pickup["status"] != VERIFYING or not (shiprocket_ready(pickup) or ithink_ready(pickup)):
            return pickup
        pickup = await self.repository.update_pickup(pickup["id"], {"status": READY, "ready_at": utcnow()})
        if pickup.get("replaces_id"):
            await self.repository.replace(pickup["replaces_id"], pickup["id"])
        if not await self.repository.has_default(pickup["boutique_id"]):
            await self.repository.make_default(pickup["boutique_id"], pickup["id"])
        return await self.repository.get_pickup(pickup["id"])


boutique_service = BoutiqueService()
