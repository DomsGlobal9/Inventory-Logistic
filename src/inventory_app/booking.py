"""Booking a parcel so that it is never booked twice, and never paid for without being booked.

One booking, step by step:
 1. the price is set aside in the shop's wallet (when the shop uses one);
 2. the attempt is saved, under a number of our own that is never used again;
 3. the cheapest courier's partner is asked, once;
 4. its answer decides:
      yes        -> the money set aside is charged, the parcel is BOOKED
      a clear no -> whatever it left at the partner is cancelled, then the other partner is tried
      no answer  -> UNKNOWN: the money stays set aside, nobody else is asked, and `settle` asks that
                    partner for our number until it is clear.

A parcel sent with `choose_courier` is booked only with the courier its shop picked: step 3 asks that one,
and a clear no takes the parcel back to the shop (WAITING_FOR_COURIER), never to another courier.

A server that stops in the middle leaves the parcel in BOOKING with the attempt saved: `settle`
treats it the same way. An attempt that was never saved was never sent.
"""
import asyncio
import logging
import re
import secrets
from datetime import timedelta
from typing import Any, Dict, List, Optional, Set
from fastapi import HTTPException
from src.boutique_app.shipment_partners import ShipmentPartners, shipment_partners
from src.config.wallet_config import (
    BOOK_TIMEOUT_SECONDS, BOOKING_STALE_SECONDS, CHECK_FIRST_SECONDS, CHECK_MAX_SECONDS, MAX_LOST_TRIES, NOT_FOUND_AFTER_SECONDS, PRICE_REFRESH_HOURS, SCALEEZY_HOLD_HOURS, UNCLEAR_ALERT_SECONDS,
)
from src.core.db import get_engine
from src.inventory_app import partners
from src.inventory_app.booking_repository import BookingRepository, booking_repository
from src.inventory_app.parcel_mapper import ParcelProblem, PreparedParcel, prepare
from src.inventory_app.partners import describe_error, neutral
from src.inventory_app.repository import utcnow
from src.logistics_app.schemas import Quote
from src.wallet_app import issues, rules
from src.wallet_app.balances import partner_accounts
from src.wallet_app.booking_words import refused_for_balance
from src.wallet_app.cod import cod_book
from src.wallet_app.ledger import NotEnoughMoney, can_spend, ledger
from src.wallet_app.money import rupees, to_paise
from src.wallet_app.services import wallet_service

logger = logging.getLogger(__name__)

READY, BOOKING, BOOKED, NEEDS_ATTENTION, UNKNOWN = "READY", "BOOKING", "BOOKED", "NEEDS_ATTENTION", "UNKNOWN"
WAITING_FOR_MONEY, WAITING_FOR_SCALEEZY, CANCELLED = "WAITING_FOR_MONEY", "WAITING_FOR_SCALEEZY", "CANCELLED"
WAITING_FOR_COURIER = "WAITING_FOR_COURIER"  # the shop picks a price first (`choose`)
# States a person (or a recharge) can book from. Never BOOKING or UNKNOWN: that is how a parcel gets two couriers.
BOOK_AGAIN = (READY, NEEDS_ATTENTION, WAITING_FOR_MONEY, WAITING_FOR_SCALEEZY)

PICKUP_KEY = {"shiprocket": "shiprocket_location", "ithink": "ithink_warehouse_id"}
CHECKING = "Checking with the courier whether it is booked. You don't need to do anything."
DELAYED = "Booking is delayed. ScaleEzy is on it; you don't need to do anything."
NOT_ANSWERING = "The couriers are not answering right now. Try again in a little while."


class Waiting(Exception):
    """The parcel is fine but has to wait: for the shop's money, or for ours."""

    def __init__(self, state: str, problem: str, shop: str):
        super().__init__(problem)
        self.state, self.problem, self.shop = state, problem, shop


class Unclear(Exception):
    """The partner may or may not have booked it."""


def our_number(parcel: Dict[str, Any]) -> str:
    """The number the partner gets: the shop's dispatch number, so people recognise it, and 8 random
    characters, because every shop has a DSP-000001 and they all share our one account."""
    seen = re.sub(r"[^A-Za-z0-9-]", "", parcel.get("dispatch_number") or parcel.get("order_number") or "")[:30]
    tail = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
    return f"{seen or 'PARCEL'}-{tail}"


def chooses(parcel: Dict[str, Any]) -> bool:
    """The shop picks the courier of this parcel itself."""
    return parcel["payload"].get("choose_courier") is True


def cod_paise(parcel: Dict[str, Any]) -> int:
    payment = parcel["payload"].get("payment") or {}
    return to_paise(payment.get("cod_amount") or 0) if str(payment.get("method") or "").strip().upper() == "COD" else 0


class ParcelBooking:
    """Works for the InventoryService it is given (its courier layer, tables and updates to Inventory)."""

    def __init__(self, service: Any, repository: BookingRepository = booking_repository, asks: ShipmentPartners = shipment_partners):
        self.service, self.repository, self.partners = service, repository, asks

    # ================= Book =================

    async def run(self, parcel: Dict[str, Any], *, came_from: str = READY, new_round: bool = True, accept_price: bool = False) -> None:
        """Book a parcel that is already claimed (state BOOKING). Always leaves it in a state that says what is next."""
        parcel_id = parcel["parcel_id"]
        booking = await self.repository.start(parcel_id)
        try:
            tried = await self.repository.attempts_of(parcel_id)
            if tried and new_round:
                await self.repository.save(parcel_id, round=booking["round"] + 1)
                booking["round"] += 1
            if tried and tried[-1]["state"] == "BOOKED":  # booked, but the server stopped before writing it down
                await self._booked(parcel, tried[-1])
                return
            await self._book(parcel, booking, [a for a in tried if a["round"] == booking["round"]], accept_price)
        except Waiting as wait:
            await self._wait(parcel, booking, wait, came_from)
        except Unclear as why:
            await self._unclear(parcel, booking, str(why))
        except ParcelProblem as problem:
            logger.warning("Parcel %s needs attention: %s", parcel_id, problem.message)
            await self._stop(parcel, problem.message, problem.shop)
        except Exception as exc:  # never leave a parcel without a next step
            logger.exception("Booking parcel %s failed unexpectedly", parcel_id)
            last = (await self.repository.attempts_of(parcel_id) or [None])[-1]
            if last and last["state"] == "BOOKED":
                return  # booked and charged by the partner: stays BOOKING, and `settle` finishes it
            if last and last["state"] in ("SENT", "LEFTOVER"):
                await self._unclear(parcel, booking, describe_error(exc))
            else:
                await self._stop(parcel, f"Booking failed unexpectedly: {describe_error(exc)}",
                                 "Booking did not work. ScaleEzy has been told; you can also try again.")

    async def _book(self, parcel: Dict[str, Any], booking: Dict[str, Any], tried: List[Dict[str, Any]], accept_price: bool) -> None:
        settings = await rules.current()
        prepared, pickup = await self._prepared(parcel)
        self._cod_allowed(parcel, settings)
        if sum(a["state"] == "NOT_FOUND" for a in tried) >= MAX_LOST_TRIES:
            answer = next((a["message"] for a in reversed(tried) if a["message"]), None)
            raise ParcelProblem(f"Sent {MAX_LOST_TRIES} times, and the partner has no such order."
                                + (f" It answered: {answer}" if answer else ""), shop=NOT_ANSWERING)
        if chooses(parcel):
            options = [self._chosen(booking, pickup)]
            try:
                hold = await self.hold_chosen(parcel, booking["price"], settings)
            except NotEnoughMoney as short:
                raise ParcelProblem(f"The wallet is {rupees(short.short_by)} short",
                                    shop=f"Add {rupees(short.short_by)} or more to your shipping wallet, then book it.") from short
        else:
            options = await self._options(prepared, pickup)
            hold = await self._hold(parcel, booking, options[0], settings, accept_price)

        # Compared with GST on both sides. What was held, without our margin and the GST on it, is that courier's real cost.
        priced_on = (hold["price_paise"] - hold["margin_paise"] - rules.percent_of(hold["margin_paise"], settings["gst_percent"]) if hold
                     else rules.real_cost(options[0], settings))
        refused: Set[str] = {a["provider"] for a in tried if a["state"] == "REFUSED"}
        said = [f"{a['provider']}: {a['message']}" for a in tried if a["state"] == "REFUSED"]
        ours_empty = any(a["no_balance"] for a in tried)
        for quote in options:
            if quote.provider in refused:
                continue
            cost = to_paise(quote.rate)
            extra = rules.real_cost(quote, settings) - priced_on
            if extra > settings["absorb_cap_paise"] and not booking["extra_approved"]:
                raise Waiting(WAITING_FOR_SCALEEZY, f"The only courier left ({quote.provider} {quote.courier_name}) costs {rupees(extra)} more than the "
                              f"price the shop saw; we absorb up to {rupees(settings['absorb_cap_paise'])}. Approve the extra, or wait. "
                              + " ".join(said), DELAYED)
            if await partner_accounts.known_empty(quote.provider, cost):
                ours_empty = True
                said.append(f"{quote.provider}: our account has less than {rupees(cost)}")
                continue
            attempt = await self._ask(parcel, booking, prepared, quote)
            if attempt["state"] == "BOOKED":
                await self._booked(parcel, attempt)
                return
            said.append(f"{quote.provider}: {attempt['message']}")
            ours_empty = ours_empty or attempt["no_balance"]
        if ours_empty:
            raise Waiting(WAITING_FOR_SCALEEZY, "Our courier account is out of money. " + "; ".join(said), DELAYED)
        words = neutral("; ".join(s.split(": ", 1)[1] for s in said))
        raise ParcelProblem("No partner booked it. " + "; ".join(said), shop=(
            f"This courier did not take the parcel: {words}. Nothing was charged. Choose another courier." if chooses(parcel)
            else f"No courier took this parcel: {words}"))

    # ---------- The shop picks the courier ----------

    async def choices(self, parcel: Dict[str, Any]) -> tuple:
        """(every courier this store and this payment can use, cheapest first; whether a partner did not answer)."""
        prepared, pickup = await self._prepared(parcel)
        self._cod_allowed(parcel, await rules.current())
        quotes, silent = await self._quotes(prepared, pickup)
        seen: Dict[str, Quote] = {}
        for quote in quotes:  # the same courier at both partners, or twice at one: the cheaper
            seen.setdefault(re.sub(r"[^a-z0-9.]+", " ", neutral(quote.courier_name).lower()).strip(), quote)
        return list(seen.values()), silent

    async def claim(self, parcel: Dict[str, Any], price: Dict[str, Any]) -> bool:
        """The shop pressed Book: the parcel and the courier picked are saved together. False: someone was first."""
        parcel_id = parcel["parcel_id"]
        await self.repository.start(parcel_id)
        async with get_engine().begin() as conn:
            if not await self.repository.move(parcel_id, (WAITING_FOR_COURIER,), BOOKING, conn, problem=None):
                return False
            await self.repository.save(parcel_id, conn, price=price, priced_at=utcnow(), price_changed=False, shop_message=None)
            return True

    async def hold_chosen(self, parcel: Dict[str, Any], price: Dict[str, Any], settings: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Set the picked price aside (once). Raises NotEnoughMoney."""
        owner, ref = ("shop", parcel["client_id"]), ("parcel", parcel["parcel_id"])
        live = await ledger.live_hold(ref)
        if live or not await wallet_service.enforced(owner):
            return live
        return await ledger.hold((await ledger.wallet_of(owner))["id"], ref, price, settings["auto_extra_limit_paise"])

    @staticmethod
    def _chosen(booking: Dict[str, Any], pickup: Dict[str, Any]) -> Quote:
        quote = Quote(**booking["price"]["courier"])
        if not pickup.get(PICKUP_KEY[quote.provider]):
            raise ParcelProblem(f"The store has no {quote.provider} pickup any more",
                                shop="This courier cannot collect from your store any more. Choose another courier.")
        return quote

    async def back_to_choice(self, parcel: Dict[str, Any], from_state: str, message: Optional[str], by: str = "system") -> bool:
        """Not booked: the money is free again, and the shop picks a courier again."""
        parcel_id = parcel["parcel_id"]
        async with get_engine().begin() as conn:
            if not await self.repository.move(parcel_id, (from_state,), WAITING_FOR_COURIER, conn, problem=None):
                return False
            await ledger.release(("parcel", parcel_id), "Not booked", by, conn)
            await self.repository.save(parcel_id, conn, shop_message=message, waiting_since=None, check_at=None, checks=0)
        await self._no_issues(parcel_id, by)
        return True

    async def _prepared(self, parcel: Dict[str, Any]) -> tuple:
        location_id = str((parcel["payload"].get("pickup") or {}).get("location_id") or "")
        pickup = await self.service.repository.get_pickup(parcel["client_id"], location_id) if location_id else None
        return prepare(parcel["payload"], pickup), pickup

    @staticmethod
    def _cod_allowed(parcel: Dict[str, Any], settings: Dict[str, Any]) -> None:
        cash, limit = cod_paise(parcel), settings["cod_limit_paise"]
        if cash and not settings["cod_enabled"]:
            raise ParcelProblem("Cash on delivery is switched off", shop="Cash on delivery is not open yet. Ask the customer to pay online, "
                                "then pack the order again.")
        if cash and limit is not None and cash > limit:
            raise ParcelProblem(f"{rupees(cash)} to collect is over the cash-on-delivery limit of {rupees(limit)}",
                                shop=f"A courier can collect up to {rupees(limit)} for one parcel; this one is {rupees(cash)}. "
                                "Ask the customer to pay some of it online.")

    async def _options(self, prepared: PreparedParcel, pickup: Dict[str, Any]) -> List[Quote]:
        """The cheapest courier of each partner, cheapest first (the shop left the courier to us)."""
        best: Dict[str, Quote] = {}
        for quote in (await self._quotes(prepared, pickup))[0]:
            best.setdefault(quote.provider, quote)
        return list(best.values())

    async def _quotes(self, prepared: PreparedParcel, pickup: Dict[str, Any]) -> tuple:
        """(every priced courier that can collect from this store, cheapest first; whether a partner did not answer)."""
        settings, usable = await rules.current(), {p for p, key in PICKUP_KEY.items() if pickup.get(key)}
        result = await self.service.logistics.get_quotes(prepared.quote_query())
        silent = any(r.status != "ok" for r in result["providers"] if r.provider in usable)
        found = sorted((q for q in result["quotes"] if q.rate is not None and q.provider in usable
                        and not (prepared.cod and q.cod_available is False)), key=lambda q: rules.real_cost(q, settings))
        if found:
            return found, silent
        answers = "; ".join(f"{r.provider}: {r.status}{f' ({r.message})' if r.message else ''}" for r in result["providers"])
        raise ParcelProblem(
            f"No courier can take this parcel from PIN {prepared.pickup.postcode} to {prepared.customer.pincode}"
            f"{' with cash on delivery' if prepared.cod else ''} through {', '.join(sorted(usable))}. Partners said: {answers}",
            shop=NOT_ANSWERING if silent else
            f"No courier offers cash on delivery to {prepared.customer.pincode}. Ask the customer to pay online, or ship it yourself."
            if prepared.cod else f"No courier delivers to {prepared.customer.pincode} yet. Change the address, or ship it yourself.")

    # ---------- The shop's money ----------

    async def _hold(self, parcel: Dict[str, Any], booking: Dict[str, Any], cheapest: Quote, settings: Dict[str, Any],
                    accept_price: bool) -> Optional[Dict[str, Any]]:
        """Set the price aside. None for a shop that does not use a wallet (as before: we simply pay)."""
        owner, ref = ("shop", parcel["client_id"]), ("parcel", parcel["parcel_id"])
        live = await ledger.live_hold(ref)
        if live:
            return live  # from before a wait: the price held is the price charged
        if not await wallet_service.enforced(owner):
            return None
        wallet = await ledger.wallet_of(owner)
        price, now = booking["price"], utcnow()
        fresh = rules.price(cheapest, await rules.margin_for(wallet["id"], settings), settings)
        if price is None:
            price = await rules.shown(parcel["payload"].get("shipping_price_id"), wallet["id"]) or fresh
            await self.repository.save(parcel["parcel_id"], price=price, priced_at=now)
        elif booking["price_changed"] and not accept_price:
            raise self._dearer(price, None)
        elif booking["priced_at"] < now - timedelta(hours=PRICE_REFRESH_HOURS):
            dearer = fresh["price_paise"] > price["price_paise"]
            await self.repository.save(parcel["parcel_id"], price=fresh, priced_at=now, price_changed=dearer and not accept_price)
            if dearer and not accept_price:
                raise self._dearer(fresh, price)
            price = fresh
        try:
            hold = await ledger.hold(wallet["id"], ref, price, settings["auto_extra_limit_paise"])
        except NotEnoughMoney as short:
            raise Waiting(WAITING_FOR_MONEY, f"{rupees(short.price)} to send, the wallet can spend {rupees(short.can_spend)}",
                          f"Add {rupees(short.short_by)} or more to your shipping wallet to send this parcel.") from short
        if booking["price_changed"]:
            await self.repository.save(parcel["parcel_id"], price_changed=False)
        return hold

    @staticmethod
    def _dearer(price: Dict[str, int], before: Optional[Dict[str, int]]) -> Waiting:
        was = f" (it was {rupees(before['price_paise'])})" if before else ""
        return Waiting(WAITING_FOR_MONEY, "The price went up while the parcel waited; the shop has to accept it",
                       f"Sending this parcel now costs {rupees(price['price_paise'])}{was}. Accept the new price to send it.")

    # ---------- One partner, asked once ----------

    async def _ask(self, parcel: Dict[str, Any], booking: Dict[str, Any], prepared: PreparedParcel, quote: Quote) -> Dict[str, Any]:
        number = our_number(parcel)
        prepared.order_number = number
        request = prepared.booking(quote.provider, quote.courier_id)  # a ParcelProblem here: nothing was sent
        attempt = await self.repository.add_attempt(
            parcel_id=parcel["parcel_id"], round=booking["round"], order_number=number, provider=quote.provider, courier_id=quote.courier_id,
            courier_name=quote.courier_name, rate=quote.rate, cost_paise=to_paise(quote.rate))
        await self.repository.touch(parcel["parcel_id"])
        left: Dict[str, Any] = {}
        try:
            answer = await asyncio.wait_for(self.service.logistics.book(request), BOOK_TIMEOUT_SECONDS)
        except HTTPException as exc:
            if exc.status_code >= 500:  # the partner fell over, could not be reached, or answered something odd
                await self.repository.note_attempt(attempt["id"], describe_error(exc))
                raise Unclear(f"{quote.provider}: {describe_error(exc)}") from exc
            message, left = describe_error(exc), getattr(exc, "left_behind", None) or {}
        except Exception as exc:
            raise Unclear(f"{quote.provider}: {describe_error(exc)}") from exc
        else:
            if answer.get("booked"):
                return await self._yes(attempt, answer)
            message = str(answer.get("message") or "no courier was assigned")
            left = {k: answer.get(k) for k in ("provider_order_id", "shipment_id")}
        return await self._no(attempt, message, left)

    async def _yes(self, attempt: Dict[str, Any], answer: Dict[str, Any]) -> Dict[str, Any]:
        text = lambda key: str(answer[key]) if answer.get(key) else None  # noqa: E731
        return await self.repository.settle_attempt(
            attempt["id"], "BOOKED", awb=text("awb"), provider_order_id=text("provider_order_id"), shipment_id=text("shipment_id"),
            tracking_url=text("tracking_url"), courier_name=text("courier_name") or attempt["courier_name"], message=text("message"))

    async def _no(self, attempt: Dict[str, Any], message: str, left: Dict[str, Any]) -> Dict[str, Any]:
        """A clear no. An order it left at the partner is cancelled first, or the parcel could get two."""
        values = {"message": message, "no_balance": refused_for_balance(message), "provider_order_id": left.get("provider_order_id"),
                  "shipment_id": left.get("shipment_id")}
        if not left.get("provider_order_id"):
            return await self.repository.settle_attempt(attempt["id"], "REFUSED", **values)
        attempt = await self.repository.settle_attempt(attempt["id"], "LEFTOVER", **values)
        return await self._cancel_leftover(attempt, "REFUSED")

    async def _cancel_leftover(self, attempt: Dict[str, Any], then: str) -> Dict[str, Any]:
        try:
            done, remark = await self.partners.cancel(attempt["provider"], None, attempt["provider_order_id"])
        except Exception as exc:
            raise Unclear(f"{attempt['provider']} still has order {attempt['order_number']} without a courier, and did not cancel it: "
                          f"{describe_error(exc)}") from exc
        if not done:
            raise Unclear(f"{attempt['provider']} still has order {attempt['order_number']} without a courier, and did not cancel it: {remark}")
        return await self.repository.settle_attempt(attempt["id"], then)

    # ================= Where a booking can end =================

    async def _booked(self, parcel: Dict[str, Any], attempt: Dict[str, Any]) -> None:
        """Booked: the charge and the new state land together. Safe to run again after a stop in the middle."""
        parcel_id, ref, now = parcel["parcel_id"], ("parcel", parcel["parcel_id"]), utcnow()
        picked = ((await self.repository.booking(parcel_id) or {}).get("price") or {}) if chooses(parcel) else {}
        # The name the shop picked stays: partners often answer with a shorter one.
        name = neutral((picked.get("courier") or {}).get("courier_name")) or attempt["courier_name"]
        await cod_book.expect(("shop", parcel["client_id"]), ref, cod_paise(parcel))
        async with get_engine().begin() as conn:
            if not await self.repository.move(
                    parcel_id, (BOOKING,), BOOKED, conn, problem=None, provider=attempt["provider"], courier_id=attempt["courier_id"],
                    courier_name=name, awb=attempt["awb"], provider_order_id=attempt["provider_order_id"],
                    shipment_id=attempt["shipment_id"], tracking_url=attempt["tracking_url"], rate=attempt["rate"], status=BOOKED,
                    status_at=now, booked_at=now):
                return
            await ledger.charge(ref, conn=conn)
            await self.repository.save(parcel_id, conn, shop_message=None, waiting_since=None, check_at=None, checks=0,
                                       cod_paise=cod_paise(parcel))
            await self.repository.note_status(parcel_id, BOOKED, now, by=picked.get("chosen_by"), conn=conn)
        await self._no_issues(parcel_id)
        extra = await partners.after_booking(attempt["provider"], {"awb": attempt["awb"], "shipment_id": attempt["shipment_id"]})
        await self.service.repository.update_parcel(parcel_id, label_url=extra["label_url"], problem=extra["problem"])
        await self.service._queue(parcel_id, status=BOOKED, at=now)

    async def _no_issues(self, parcel_id: str, by: str = "system") -> None:
        for kind in ("waiting-for-us", "booking-unclear"):
            await issues.close_issue(f"{kind}:{parcel_id}", by)

    async def _stop(self, parcel: Dict[str, Any], problem: str, shop: str) -> None:
        """Nothing is booked and a person has to do something: the money is free again."""
        if chooses(parcel):
            if await self.back_to_choice(parcel, BOOKING, shop):
                await self.service.repository.update_parcel(parcel["parcel_id"], problem=problem)
            return
        async with get_engine().begin() as conn:
            if await self.repository.move(parcel["parcel_id"], (BOOKING,), NEEDS_ATTENTION, conn, problem=problem):
                await ledger.release(("parcel", parcel["parcel_id"]), "Not booked", conn=conn)
                await self.repository.save(parcel["parcel_id"], conn, shop_message=shop, waiting_since=None, check_at=None, checks=0)
        await self._no_issues(parcel["parcel_id"])

    async def _wait(self, parcel: Dict[str, Any], booking: Dict[str, Any], wait: Waiting, came_from: str) -> None:
        parcel_id = parcel["parcel_id"]
        since = booking["waiting_since"] if came_from == wait.state and booking["waiting_since"] else utcnow()
        async with get_engine().begin() as conn:
            await self.repository.move(parcel_id, (BOOKING,), wait.state, conn, problem=wait.problem)
            await self.repository.save(parcel_id, conn, shop_message=wait.shop, waiting_since=since, check_at=None, checks=0)
        if wait.state == WAITING_FOR_SCALEEZY:
            await issues.open_issue("waiting-for-us", f"waiting-for-us:{parcel_id}", f"{parcel.get('dispatch_number') or parcel_id}: {wait.problem}",
                                    "urgent", {"parcel_id": parcel_id, "client_id": parcel["client_id"]})
        else:
            await self._no_issues(parcel_id)

    async def _unclear(self, parcel: Dict[str, Any], booking: Dict[str, Any], why: str) -> None:
        parcel_id = parcel["parcel_id"]
        booking = await self.repository.booking(parcel_id) or booking
        wait = min(CHECK_FIRST_SECONDS * 2 ** min(booking["checks"], 10), CHECK_MAX_SECONDS)
        logger.warning("Parcel %s: no clear answer, asking again in %ds: %s", parcel_id, wait, why)
        async with get_engine().begin() as conn:
            await self.repository.move(parcel_id, (BOOKING,), UNKNOWN, conn, problem=f"No clear answer. {why}")
            await self.repository.save(parcel_id, conn, shop_message=CHECKING, check_at=utcnow() + timedelta(seconds=wait), checks=booking["checks"] + 1)
        attempts = await self.repository.attempts_of(parcel_id)
        if attempts and attempts[-1]["created_at"] < utcnow() - timedelta(seconds=UNCLEAR_ALERT_SECONDS):
            await issues.open_issue("booking-unclear", f"booking-unclear:{parcel_id}", f"{attempts[-1]['order_number']}: still not clear whether "
                                    f"{attempts[-1]['provider']} booked it. Look in the partner's panel and say which. {why}", "urgent",
                                    {"parcel_id": parcel_id, "client_id": parcel["client_id"]})

    # ================= Finding out (worker) =================

    async def settle_unclear(self) -> int:
        """Every parcel whose booking is not clear, or was cut off by a restart."""
        stale = utcnow() - timedelta(seconds=BOOKING_STALE_SECONDS)
        done = 0
        for parcel in await self.repository.unclear(stale):
            try:
                await self.settle(parcel, stale)
                done += 1
            except Exception:
                logger.exception("Settling parcel %s failed", parcel["parcel_id"])
        return done

    async def settle(self, parcel: Dict[str, Any], stale) -> None:
        parcel_id, state, booking = parcel["parcel_id"], parcel["state"], parcel["booking"]
        if not await self.repository.move(parcel_id, (state,), BOOKING, untouched_since=stale if state == BOOKING else None):
            return  # someone else is on it
        if booking is None:
            # Cut off by a version that did not save its attempts: only the partner's panel can tell.
            await self.repository.start(parcel_id)
            await self._stop(parcel, "The server stopped while booking this parcel. Check the partner's panel before booking again, "
                             "so it is not booked twice", "ScaleEzy is checking whether this parcel is booked. Please do not book it again yet.")
            await issues.open_issue("booking-unclear", f"booking-unclear:{parcel_id}", f"{parcel.get('dispatch_number') or parcel_id}: the server "
                                    "stopped while booking it. Look in the partner's panel before anyone books it again.", "urgent",
                                    {"parcel_id": parcel_id, "client_id": parcel["client_id"]})
            return
        last = (await self.repository.attempts_of(parcel_id) or [None])[-1]
        try:
            if last and last["state"] == "SENT":
                last = await self._find(last)
            elif last and last["state"] == "LEFTOVER":
                last = await self._cancel_leftover(last, "REFUSED" if last["message"] else "NOT_FOUND")
        except Unclear as why:
            await self._unclear(parcel, booking, str(why))
            return
        if last and last["state"] == "BOOKED":
            await self._booked(parcel, last)
        else:
            await self.run(parcel, new_round=False)
        await self.service.send_due_updates(parcel_id)

    async def _find(self, attempt: Dict[str, Any]) -> Dict[str, Any]:
        """Ask the partner for our number. It is ours alone, so what it finds is this parcel."""
        provider, number = attempt["provider"], attempt["order_number"]
        try:
            found = await self.partners.find(provider, number, attempt["created_at"].date())
        except Exception as exc:
            raise Unclear(f"{provider} could not be asked: {describe_error(exc)}") from exc
        if found and found.get("awb"):
            url = f"https://shiprocket.co/tracking/{found['awb']}" if provider == "shiprocket" else None
            return await self._yes(attempt, {"tracking_url": url, **found})
        if attempt["created_at"] > utcnow() - timedelta(seconds=NOT_FOUND_AFTER_SECONDS):
            raise Unclear(f"{provider} does not show {number} {'with a courier ' if found else ''}yet")
        if not found:
            return await self.repository.settle_attempt(attempt["id"], "NOT_FOUND")
        if not found.get("provider_order_id"):
            raise Unclear(f"{provider} has {number} without a tracking number")  # a person decides, after the alert
        # No message: the courier never refused, so once this is cancelled the same partner may be asked again.
        attempt = await self.repository.settle_attempt(attempt["id"], "LEFTOVER", message=None, provider_order_id=str(found["provider_order_id"]),
                                                       shipment_id=str(found["shipment_id"]) if found.get("shipment_id") else None)
        return await self._cancel_leftover(attempt, "NOT_FOUND")

    async def decide(self, parcel: Dict[str, Any], booked: bool, answer: Dict[str, Any], by: str) -> bool:
        """Staff looked in the partner's panel. False when the parcel is not waiting for that."""
        if not await self.repository.move(parcel["parcel_id"], (UNKNOWN,), BOOKING):
            return False
        last = (await self.repository.attempts_of(parcel["parcel_id"]))[-1]
        if booked:
            await self._booked(parcel, await self._yes(last, {**answer, "message": f"Found by {by}"}))
        else:
            await self.repository.settle_attempt(last["id"], "NOT_FOUND", message=f"Not booked, says {by}")
            await self.run(parcel, new_round=False)
        await self.service.send_due_updates(parcel["parcel_id"])
        return True

    # ================= Parcels that wait (worker, and after a recharge) =================

    async def book_waiting(self, client_id: Optional[str] = None) -> int:
        """Book what can go now, oldest first. One that still does not fit does not hold up a smaller one behind it."""
        usual = (await rules.current())["auto_extra_limit_paise"]
        tried = 0
        for parcel in await self.repository.in_state((WAITING_FOR_MONEY, WAITING_FOR_SCALEEZY), client_id):
            try:
                if await self._can_go(parcel, usual):
                    tried += 1
                    await self.service.book(parcel["parcel_id"], again=True)
            except Exception as exc:
                logger.warning("Waiting parcel %s could not be booked: %s", parcel["parcel_id"], describe_error(exc))
        return tried

    async def _can_go(self, parcel: Dict[str, Any], usual_limit: int) -> bool:
        booking, owner, ref = parcel["booking"], ("shop", parcel["client_id"]), ("parcel", parcel["parcel_id"])
        if parcel["state"] == WAITING_FOR_SCALEEZY:
            if await partner_accounts.rose_since(booking["updated_at"]):
                return True
            if chooses(parcel):
                if booking["waiting_since"] < utcnow() - timedelta(hours=SCALEEZY_HOLD_HOURS):  # the prices are old by now
                    await self.back_to_choice(parcel, WAITING_FOR_SCALEEZY, "ScaleEzy could not book this parcel within a day. Nothing was "
                                              "charged. Choose a courier again.")
                return False
            if booking["waiting_since"] < utcnow() - timedelta(hours=SCALEEZY_HOLD_HOURS) and await ledger.live_hold(ref):
                # Our problem should not keep the shop's money tied up.
                await ledger.release(ref, "We could not book it within a day")
                await self.service.repository.update_parcel(parcel["parcel_id"], problem=parcel["problem"])
                await self.repository.save(parcel["parcel_id"], shop_message="ScaleEzy could not book this parcel within a day, so its money is free "
                                           "again. You can unpack it, or keep waiting: it goes as soon as we can send it.")
            return False
        if booking["price_changed"]:
            return False  # the shop has not seen and accepted the new price
        if not await wallet_service.enforced(owner):
            return True
        wallet = await ledger.wallet_of(owner)
        return can_spend(wallet, usual_limit) >= booking["price"]["price_paise"]
