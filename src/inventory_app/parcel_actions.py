"""What a shop can see and do with its parcels. Every call names the shop: another shop's parcel is
"not found". No answer names a courier partner, and none shows what we pay."""
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
from src.config.wallet_config import COD_LATE_DAYS, PRICE_VALID_MINUTES, REMIND_AFTER_DAYS
from src.core.db import get_engine
from src.inventory_app.booking import (
    BOOK_AGAIN, BOOKED, BOOKING, CANCELLED, CHECKING, NEEDS_ATTENTION, NOT_ANSWERING, PICKUP_KEY, UNKNOWN, WAITING_FOR_MONEY,
    WAITING_FOR_COURIER, WAITING_FOR_SCALEEZY, chooses,
)
from src.inventory_app.parcel_mapper import ParcelProblem, customer_pincode, read_payload
from src.inventory_app.partners import describe_error, names_a_partner, neutral
from src.inventory_app.repository import utcnow
from src.inventory_app.schemas import FINAL_STATUSES
from src.logistics_app.schemas import QuoteQuery
from src.wallet_app import issues, rules
from src.wallet_app.cod import cod_book
from src.wallet_app.ledger import NotEnoughMoney, can_spend, ledger
from src.wallet_app.money import rupees
from src.wallet_app.rules import WalletError
from src.wallet_app.services import wallet_service

logger = logging.getLogger(__name__)

NOT_SENT = (*BOOK_AGAIN, WAITING_FOR_COURIER)  # nothing is at a courier yet: it can simply be stopped
ON_THE_WAY = ("PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY")
WITH_LABEL = (BOOKED, *ON_THE_WAY, "FAILED_ATTEMPT")
# The shop's tabs: which states / statuses each one holds.
TABS = {
    "to_book": {"states": (WAITING_FOR_COURIER,)},
    "to_fix": {"states": (NEEDS_ATTENTION, WAITING_FOR_MONEY)},
    "being_booked": {"states": ("READY", BOOKING, UNKNOWN, WAITING_FOR_SCALEEZY)},
    "to_hand_over": {"states": (BOOKED,), "statuses": (BOOKED,)},
    "on_the_way": {"states": (BOOKED,), "statuses": ON_THE_WAY},
    "failed_attempts": {"states": (BOOKED,), "statuses": ("FAILED_ATTEMPT",)},
    "returning": {"states": (BOOKED,), "statuses": ("RTO_INITIATED", "RTO_DELIVERED")},
    "delivered": {"states": (BOOKED,), "statuses": ("DELIVERED",)},
}


def capabilities(parcel: Dict[str, Any], booking: Optional[Dict[str, Any]]) -> Dict[str, bool]:
    """What can be done with this parcel right now, so a screen shows only real choices."""
    state, status, provider = parcel["state"], parcel.get("status"), parcel.get("provider")
    waiting = state == BOOKED and status == BOOKED
    labelled = state == BOOKED and bool(parcel.get("awb")) and status in WITH_LABEL
    return {
        "can_book": state == WAITING_FOR_COURIER,
        "can_cancel": waiting or state in NOT_SENT,
        "can_book_again": state in (NEEDS_ATTENTION, WAITING_FOR_MONEY, WAITING_FOR_SCALEEZY) and not (booking or {}).get("price_changed"),
        "must_accept_price": state == WAITING_FOR_MONEY and bool((booking or {}).get("price_changed")),
        "has_label": labelled,
        "has_manifest": labelled and provider == "ithink",
        "can_request_pickup": waiting and provider == "shiprocket" and bool(parcel.get("shipment_id")),
        "can_change_address": waiting and provider == "shiprocket" and bool(parcel.get("provider_order_id")),
        "can_mark_paid": labelled and provider == "ithink" and bool((booking or {}).get("cod_paise")),
        "can_retry_delivery": state == BOOKED and status == "FAILED_ATTEMPT" and bool(parcel.get("awb")),
    }


class ParcelActions:
    def __init__(self, service: Any):
        self.service = service

    @property
    def booking(self):
        return self.service.booking

    @property
    def partners(self):
        return self.service.booking.partners

    @property
    def rows(self):
        return self.service.booking.repository

    async def own(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        parcel = await self.service.repository.get_parcel(parcel_id)
        if parcel is None or parcel["client_id"] != client_id:
            raise WalletError(404, "No such parcel in this shop")
        return parcel

    # ================= Looking =================

    async def _views(self, client_id: str, parcels: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        ids = [p["parcel_id"] for p in parcels]
        bookings, holds = await self.rows.bookings_for(ids), await ledger.holds_for("parcel", ids)
        free = None
        if any(p["state"] == WAITING_FOR_MONEY for p in parcels):
            wallet = await ledger.wallet_of(("shop", client_id))
            free = can_spend(wallet, (await rules.current())["auto_extra_limit_paise"])
        return [self._view(p, bookings.get(p["parcel_id"]), holds.get(p["parcel_id"]), free) for p in parcels]

    @staticmethod
    def _view(parcel: Dict[str, Any], booking: Optional[Dict[str, Any]], hold: Optional[Dict[str, Any]], free: Optional[int]) -> Dict[str, Any]:
        booking = booking or {}
        state, message = parcel["state"], None
        price = {} if state == WAITING_FOR_COURIER else hold or booking.get("price") or {}
        if state == WAITING_FOR_COURIER:
            message = booking.get("shop_message")  # why the last courier did not take it, if one was asked
        if state in (NEEDS_ATTENTION, WAITING_FOR_MONEY, WAITING_FOR_SCALEEZY, UNKNOWN):
            # `problem` is for our staff. Only a parcel from before bookings were kept has no words for the shop.
            message = booking.get("shop_message") or "This parcel is not booked yet. Book it again, or ask ScaleEzy for help."
        if state == WAITING_FOR_MONEY and not booking.get("price_changed") and free is not None and price:
            short = price["price_paise"] - free  # worked out now: part of the money may have come in since
            message = (f"Add {rupees(short)} or more to your shipping wallet to send this parcel." if short > 0
                       else "Your wallet has enough now. This parcel is sent in a moment.")
        since = booking.get("waiting_since")
        return {
            **{k: parcel.get(k) for k in ("parcel_id", "order_number", "dispatch_number", "state", "status", "status_at", "courier_name", "awb",
                                          "received_at", "booked_at")},
            # The partners' own tracking pages carry their name in the address; the timeline says the same without it.
            "tracking_url": None if names_a_partner(parcel.get("tracking_url")) else parcel.get("tracking_url"),
            "message": message, "price_paise": price.get("price_paise"), "return_price_paise": price.get("return_paise"),
            "paid": bool(hold and hold["state"] == "CHARGED"), "refunded_paise": hold["refunded_paise"] if hold else 0,
            "cod_paise": booking.get("cod_paise") or 0, "waiting_since": since,
            "remind_owner": state == WAITING_FOR_MONEY and bool(since) and since < utcnow() - timedelta(days=REMIND_AFTER_DAYS),
            "can": capabilities(parcel, booking),
        }

    async def view(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        parcel = await self.own(client_id, parcel_id)
        view = (await self._views(client_id, [parcel]))[0]
        view["timeline"] = [{"status": h["status"], "at": h["at"], "note": neutral(h["note"]) or None} for h in await self.rows.timeline(parcel_id)]
        return view

    async def list(self, client_id: str, tab: Optional[str], q: Optional[str], since: Optional[datetime], until: Optional[datetime],
                   limit: int, offset: int) -> Dict[str, Any]:
        wanted = TABS.get(tab or "", {})
        total, parcels = await self.rows.search(client_id, wanted.get("states"), wanted.get("statuses"), q, since, until, limit, offset)
        return {"total": total, "parcels": await self._views(client_id, parcels)}

    async def summary(self, client_id: str) -> Dict[str, Any]:
        counts = await self.rows.counts(client_id)
        tabs = {name: sum(n for state, status, n in counts if state in tab["states"] and ("statuses" not in tab or status in tab["statuses"]))
                for name, tab in TABS.items()}
        wallet = await wallet_service.view(await ledger.wallet_of(("shop", client_id)))
        return {"tabs": tabs, "wallet": wallet, "cod": await cod_book.totals(wallet["wallet_id"])}

    # ================= The price, before the box is closed =================

    async def price(self, client_id: str, location_id: str, query: Dict[str, Any]) -> Dict[str, Any]:
        pickup = await self.service.repository.get_pickup(client_id, location_id)
        usable = {p for p, key in PICKUP_KEY.items() if pickup and pickup.get(key)}
        if not usable:
            raise WalletError(409, "ScaleEzy is setting up courier pickups for this store. You don't need to do anything.")
        answer, settings = await self.service.logistics.get_quotes(QuoteQuery(pickup_postcode=pickup["postcode"], **query)), await rules.current()
        options = sorted((q for q in answer["quotes"] if q.provider in usable and q.rate is not None
                          and not (query.get("cod") and q.cod_available is False)), key=lambda q: rules.real_cost(q, settings))
        if not options:
            if any(r.status != "ok" for r in answer["providers"] if r.provider in usable):
                raise WalletError(503, NOT_ANSWERING)
            raise WalletError(409, f"No courier {'offers cash on delivery' if query.get('cod') else 'delivers'} to {query['delivery_postcode']}.")
        wallet = await ledger.wallet_of(("shop", client_id))
        price = rules.price(options[0], await rules.margin_for(wallet["id"], settings), settings)
        price_id = rules.new_price_id()
        await rules.remember(wallet["id"], {price_id: price})
        free = can_spend(wallet, settings["auto_extra_limit_paise"])
        in_use = await wallet_service.enforced(("shop", client_id))
        return {"price_id": price_id, "price_paise": price["price_paise"], "return_price_paise": price["return_paise"],
                "courier_name": neutral(options[0].courier_name), "estimated_delivery_days": options[0].estimated_delivery_days,
                "wallet_in_use": in_use, "can_spend_paise": free, "enough": not in_use or free >= price["price_paise"],
                "short_by_paise": max(price["price_paise"] - free, 0) if in_use else 0}

    # ================= The shop picks the courier =================

    async def prices(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        """Every courier for a parcel that waits for one, with its final price."""
        parcel = await self.own(client_id, parcel_id)
        if parcel["state"] != WAITING_FOR_COURIER:
            raise WalletError(409, "This parcel is not waiting for a courier any more.")
        try:
            quotes, partial = await self.booking.choices(parcel)
        except ParcelProblem as problem:
            raise WalletError(503 if problem.shop == NOT_ANSWERING else 409, problem.shop) from problem
        settings, wallet = await rules.current(), await ledger.wallet_of(("shop", client_id))
        margin, free = await rules.margin_for(wallet["id"], settings), can_spend(wallet, settings["auto_extra_limit_paise"])
        in_use = await wallet_service.enforced(("shop", client_id))
        fastest = min((q.estimated_delivery_days for q in quotes if q.estimated_delivery_days is not None), default=None)
        kept, options = {}, []
        for quote in quotes:
            price_id, price = rules.new_price_id(), rules.price(quote, margin, settings)
            kept[price_id] = {**price, "price_id": price_id, "parcel_id": parcel_id,
                              "courier": quote.model_dump(include={"provider", "courier_id", "courier_name", "rate"})}
            short = max(price["price_paise"] - free, 0) if in_use else 0
            options.append({"price_id": price_id, "courier_name": neutral(quote.courier_name) or "Courier", "price_paise": price["price_paise"],
                            "return_price_paise": price["return_paise"], "estimated_delivery_days": quote.estimated_delivery_days,
                            "cheapest": not options, "fastest": fastest is not None and quote.estimated_delivery_days == fastest,
                            "enough": not short, "short_by_paise": short})
            if options[-1]["fastest"]:
                fastest = None  # one only: the cheapest of the fastest
        until = utcnow() + timedelta(minutes=PRICE_VALID_MINUTES)
        await rules.remember(wallet["id"], kept)
        return {"options": options, "partial": partial, "wallet_in_use": in_use, "can_spend_paise": free, "valid_until": until}

    async def book_chosen(self, client_id: str, parcel_id: str, price_id: str, by: str) -> Dict[str, Any]:
        """Book the courier behind this price, and no other. Pressed twice books once."""
        parcel = await self.own(client_id, parcel_id)
        if parcel["state"] == WAITING_FOR_COURIER:
            wallet = await ledger.wallet_of(("shop", client_id))
            price = await rules.shown(price_id, wallet["id"])
            if not price or price.get("parcel_id") != parcel_id:
                raise WalletError(409, "These prices are too old. Look at the prices again, then book.")
            if await self.booking.claim(parcel, {**price, "chosen_by": by}):
                try:
                    await self.booking.hold_chosen(parcel, price, await rules.current())
                except NotEnoughMoney as short:
                    await self.booking.back_to_choice(parcel, BOOKING, None, by)
                    raise WalletError(409, f"Add {rupees(short.short_by)} or more to your shipping wallet to book this courier.",
                                      {"short_by_paise": short.short_by}) from short
                await self.booking.run(parcel, came_from=WAITING_FOR_COURIER)
                await self.service.send_due_updates(parcel_id)
                return await self.view(client_id, parcel_id)
        if ((await self.rows.booking(parcel_id) or {}).get("price") or {}).get("price_id") != price_id or parcel["state"] == CANCELLED:
            raise WalletError(409, "This parcel is not waiting for a courier any more.")
        return await self.view(client_id, parcel_id)  # pressed twice

    # ================= Doing =================

    async def _asked(self, call) -> Any:
        """A call to the partner; whatever goes wrong there is told without its name."""
        try:
            return await call
        except WalletError:
            raise
        except Exception as exc:
            raise WalletError(502, f"The courier could not be asked: {neutral(describe_error(exc))}") from exc

    async def _allowed(self, client_id: str, parcel_id: str, what: str, otherwise: str) -> Dict[str, Any]:
        parcel = await self.own(client_id, parcel_id)
        if not capabilities(parcel, await self.rows.booking(parcel_id))[what]:
            raise WalletError(409, otherwise)
        return parcel

    async def cancel(self, client_id: str, parcel_id: str, by: str) -> Dict[str, Any]:
        """Before pickup. Booked: the courier cancels first, then the money comes back. Not booked yet: just stopped."""
        parcel = await self.own(client_id, parcel_id)
        if CANCELLED in (parcel["state"], parcel.get("status")):
            return await self.view(client_id, parcel_id)  # pressed twice
        if parcel["state"] in NOT_SENT:
            await self._drop(parcel, by)
        elif parcel["state"] == BOOKED and parcel["status"] == BOOKED:
            done, remark = await self._asked(self.partners.cancel(parcel["provider"], parcel.get("awb"), parcel.get("provider_order_id")))
            if not done:
                raise WalletError(409, f"The courier did not cancel it: {neutral(remark) or 'no reason given'}")
            await self.service.new_status(parcel, CANCELLED, utcnow(), by=by)
        elif parcel["state"] == BOOKED:
            raise WalletError(409, "The courier has this parcel already. Ask for it back when it is delivered or refused.")
        else:
            raise WalletError(409, CHECKING + " You can cancel it after that.")
        await self.service.send_due_updates(parcel_id)
        return await self.view(client_id, parcel_id)

    async def _drop(self, parcel: Dict[str, Any], by: str) -> None:
        parcel_id, now = parcel["parcel_id"], utcnow()
        async with get_engine().begin() as conn:
            if not await self.rows.move(parcel_id, NOT_SENT, CANCELLED, conn, problem=None, status=CANCELLED, status_at=now):
                raise WalletError(409, "This parcel is being booked right now. Try again in a minute.")
            await ledger.release(("parcel", parcel_id), "Unpacked before it was booked", by, conn)
            await self.rows.note_status(parcel_id, CANCELLED, now, "Not sent", by, conn)
        await self.booking._no_issues(parcel_id, by)
        await self.service._queue(parcel_id, status=CANCELLED, at=now, note="Unpacked before it was booked")

    async def accept_price(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        await self._allowed(client_id, parcel_id, "must_accept_price", "There is no new price to accept for this parcel.")
        await self.service.book(parcel_id, again=True, accept_price=True)
        return await self.view(client_id, parcel_id)

    async def book_again(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        parcel = await self._allowed(client_id, parcel_id, "can_book_again", "This parcel is not waiting to be booked again.")
        if chooses(parcel):
            await self.booking.back_to_choice(parcel, parcel["state"], None)
            return await self.view(client_id, parcel_id)
        await self.service.book(parcel_id, again=True)
        return await self.view(client_id, parcel_id)

    async def request_pickup(self, client_id: str, parcel_id: str) -> Dict[str, Any]:
        parcel = await self.own(client_id, parcel_id)
        if parcel["state"] != BOOKED or parcel["status"] != BOOKED:
            raise WalletError(409, "Only a booked parcel that has not been collected can get a pickup request.")
        if not capabilities(parcel, None)["can_request_pickup"]:
            raise WalletError(409, "This courier collects booked parcels without a request.")
        answer = await self._asked(self.partners.request_pickup(parcel["shipment_id"]))
        if not answer.get("scheduled"):
            raise WalletError(409, f"The courier did not take the pickup request: {neutral(answer.get('message')) or 'no reason given'}")
        return {"requested": True, "pickup_date": answer.get("pickup_scheduled_date")}

    async def label(self, client_id: str, parcel_id: str) -> bytes:
        """The label PDF itself, so a partner's link (which can expire) never reaches the shop."""
        parcel = await self._allowed(client_id, parcel_id, "has_label", "There is no label for this parcel.")

        async def fetch():
            url = parcel.get("label_url") or await self.partners.label_url(parcel["provider"], parcel.get("awb"), parcel.get("shipment_id"))
            if not url:
                raise ValueError("there is no label yet")
            if url != parcel.get("label_url"):
                await self.service.repository.update_parcel(parcel_id, label_url=url, problem=None)
            return await self.partners.download(url)
        return await self._asked(fetch())

    async def manifest(self, client_id: str, parcel_id: str) -> bytes:
        parcel = await self._allowed(client_id, parcel_id, "has_manifest", "This courier makes the handover sheet at pickup: the label is enough.")

        async def fetch():
            url = await self.partners.manifest_url(parcel["provider"], parcel.get("awb"), parcel.get("shipment_id"))
            if not url:
                raise ValueError("there is no handover sheet yet")
            return await self.partners.download(url)
        return await self._asked(fetch())

    async def failed_delivery(self, client_id: str, parcel_id: str, action: str, day: Optional[date], remark: Optional[str],
                              phone: Optional[str], address: Optional[str], by: str) -> Dict[str, Any]:
        parcel = await self.own(client_id, parcel_id)
        if parcel["state"] != BOOKED or parcel["status"] != "FAILED_ATTEMPT":
            raise WalletError(409, "Only a parcel whose delivery failed can be retried or sent back.")
        if not capabilities(parcel, None)["can_retry_delivery"]:
            raise WalletError(409, "This parcel has no tracking number: contact ScaleEzy.")
        what = f"{parcel.get('dispatch_number') or parcel_id} of {client_id}, {parcel['provider']} {parcel['awb']}"
        try:
            done, answer = await self._asked(self.partners.failed_delivery(parcel["provider"], parcel["awb"], action, day, remark, phone, address))
        except WalletError as exc:
            await issues.answer_refused("parcel", parcel_id, what, exc.message)
            raise
        if not done:
            await issues.answer_refused("parcel", parcel_id, what, answer)
            raise WalletError(409, f"The courier did not take it: {neutral(answer) or 'no reason given'}. ScaleEzy is told and will arrange it.")
        await issues.answer_settled("parcel", parcel_id, by, "The courier took the answer")
        note = f"Asked the courier to deliver again on {day.isoformat()}" if action == "reattempt" else f"Asked the courier to send it back: {remark}"
        await self.rows.note_status(parcel_id, "FAILED_ATTEMPT", utcnow(), note, by)
        return await self.view(client_id, parcel_id)

    async def change_address(self, client_id: str, parcel_id: str, customer: Dict[str, Any], by: str) -> Dict[str, Any]:
        """Before pickup and to the same PIN code: another PIN is another courier and another price."""
        parcel = await self.own(client_id, parcel_id)
        if parcel["state"] != BOOKED or parcel["status"] != BOOKED:
            raise WalletError(409, "The address can only change before the courier collects the parcel.")
        if not capabilities(parcel, None)["can_change_address"]:
            raise WalletError(409, "This courier cannot change the address after booking: cancel it and pack the order again with the new address.")
        if customer["pincode"] != customer_pincode(read_payload(parcel["payload"])):
            raise WalletError(409, "A new PIN code changes the courier and the price: cancel it and pack the order again.")
        await self._asked(self.partners.change_address(parcel["provider_order_id"], customer))
        await self.rows.note_status(parcel_id, BOOKED, utcnow(), "Delivery address changed", by)
        return await self.view(client_id, parcel_id)

    async def mark_paid(self, client_id: str, parcel_id: str, by: str) -> Dict[str, Any]:
        """The customer paid the shop: the courier stops collecting cash."""
        parcel, booking = await self.own(client_id, parcel_id), await self.rows.booking(parcel_id)
        if not (booking or {}).get("cod_paise"):
            raise WalletError(409, "This parcel is paid already: the courier collects nothing.")
        if not capabilities(parcel, booking)["can_mark_paid"]:
            raise WalletError(409, "This courier cannot stop collecting cash now: contact ScaleEzy.")
        await self._asked(self.partners.mark_paid(parcel["awb"]))
        await cod_book.withdraw(("parcel", parcel_id), "The customer paid the shop", by)
        await self.rows.save(parcel_id, cod_paise=0)
        await self.rows.note_status(parcel_id, parcel["status"], utcnow(), "Changed to prepaid: the courier collects no cash", by)
        return await self.view(client_id, parcel_id)

    # ================= Cash on delivery =================

    async def cod(self, client_id: str) -> Dict[str, Any]:
        """Expected, received, late: for the shop's COD tab."""
        wallet = await ledger.wallet_of(("shop", client_id))
        still_open = [e for e in await cod_book.open_parcels(wallet["id"]) if e["ref_kind"] == "parcel"]
        late_before, rows = utcnow() - timedelta(days=COD_LATE_DAYS), []
        for entry in still_open:
            parcel = await self.service.repository.get_parcel(entry["ref_id"])
            if parcel and parcel["client_id"] == client_id:
                delivered = parcel["status"] == "DELIVERED"
                rows.append({"parcel_id": parcel["parcel_id"], "order_number": parcel["order_number"], "awb": parcel["awb"], "status": parcel["status"],
                             "amount_paise": entry["amount_paise"], "delivered_at": parcel["status_at"] if delivered else None,
                             "late": delivered and parcel["status_at"] < late_before})
        return {**await cod_book.totals(wallet["id"]), "waiting": rows}

    async def open_count(self, client_id: str) -> int:
        """Parcels not finished yet: Logistics cannot be switched off while there are any."""
        return sum(n for state, status, n in await self.rows.counts(client_id) if state != CANCELLED and status not in FINAL_STATUSES)

