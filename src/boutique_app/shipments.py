"""A boutique's courier quotes and shipments, without the boutique ever dealing with a partner.

Quotes come from the boutique's own ready pickup, and only from partners that can collect there;
each option is an opaque quote_id. Booking names only the quote_id: we know which partner and
courier it stands for, book it, and keep the shipment under the boutique. Everything after (a
booking whose answer never came, cancelling, the pickup request, the label, where the parcel
is) goes through the shipment's ID here.

Booking is charged by the partner, so it follows one order every time: the shipment is saved
as BOOKING first (its order number is unique, so a second attempt with the same number is
refused before anything is sent), the partner is called once, and the answer is recorded.
A refusal (4xx) is FAILED: nothing was booked. No clear answer (timeout, 5xx) is UNKNOWN:
it may have gone through, and `check` asks the partner before anyone books again.

When the boutique's wallet is enabled (src/wallet_app), the quoted rate is held from it before the
shipment is saved (not enough = refused, nothing saved or sent), and every change of the
shipment's status settles that money: spent once booked, given back when not booked or cancelled.
"""
import asyncio
import logging
import re
import uuid
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from src.boutique_app.services import BoutiqueService, PickupError, boutique_service
from src.boutique_app.shipment_partners import ShipmentPartners, shipment_partners
from src.boutique_app.shipment_repository import DuplicateOrderNumber, ShipmentRepository
from src.boutique_app.shipment_schemas import (
    BOOKED, BOOKING, CANCELLED, FAILED, NOT_BOOKED, TRACKED, UNKNOWN, BookIn, FailedDeliveryIn, QuoteQueryIn,
)
from src.config.boutique_config import NOT_FOUND_GRACE_SECONDS, QUOTE_TTL_SECONDS
from src.config.logistics_config import AFTER_BOOKING_TIMEOUT_SECONDS
from src.inventory_app.partners import describe_error, partner_time, to_inventory_status
from src.inventory_app.repository import utcnow
from src.logistics_app.schemas import BookShipmentRequest, QuoteQuery, ShipmentAddress, ShipmentPickup
from src.wallet_app.services import WalletError, WalletService, wallet_service

logger = logging.getLogger(__name__)

PICKUP_KEY = {"shiprocket": "shiprocket_location", "ithink": "ithink_warehouse_id"}
LABEL_STATUSES = (BOOKED, "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "FAILED_ATTEMPT")
CANCELLABLE = (BOOKED, NOT_BOOKED)
# A parcel never goes back: a later reading only counts when it is as far along or further.
# Returns, cancellations and losses always count.
RANK = {BOOKED: 0, "PICKED_UP": 1, "IN_TRANSIT": 2, "OUT_FOR_DELIVERY": 3, "FAILED_ATTEMPT": 3,
        "DELIVERED": 4, "RTO_INITIATED": 5, "RTO_DELIVERED": 6, CANCELLED: 7, "LOST": 7}

_PARTNER_WORDS = re.compile(r"\b(shiprocket|ithink(\s*logistics)?)\b", re.IGNORECASE)


class ShipmentError(PickupError):
    def __init__(self, status: int, message: str, shipment: Optional[Dict[str, Any]] = None):
        super().__init__(status, message)
        self.shipment = shipment


def neutral(text: Optional[str]) -> str:
    """A partner's message, with no partner named in it (boutiques do not deal with them)."""
    return _PARTNER_WORDS.sub("the courier partner", str(text or "")).strip()


def _field(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _detail(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("detail") or detail
    return str(detail)


class ShipmentService:
    def __init__(self, repository: Optional[ShipmentRepository] = None, boutiques: Optional[BoutiqueService] = None,
                 partners: Optional[ShipmentPartners] = None, wallet: Optional[WalletService] = None):
        self.repository = repository or ShipmentRepository()
        self.boutiques = boutiques or boutique_service
        self.partners = partners or shipment_partners
        self.wallet = wallet or wallet_service

    # ================= Quotes (free) =================

    async def quotes(self, boutique_id: str, query: QuoteQueryIn) -> Dict[str, Any]:
        pickup = await self.boutiques.booking_pickup(boutique_id, query.pickup_id)
        ready = {provider for provider, key in PICKUP_KEY.items() if pickup.get(key)}
        answer = await self.partners.quotes(QuoteQuery(
            pickup_postcode=pickup["postcode"], delivery_postcode=query.delivery_postcode, weight=query.weight,
            length=query.length, breadth=query.breadth, height=query.height, cod=query.cod,
            declared_value=query.declared_value, mode=query.mode))
        rows, options = [], []
        for quote in answer.get("quotes") or []:
            provider = _field(quote, "provider")
            if provider not in ready or (query.cod and _field(quote, "cod_available") is False):
                continue
            quote_id = uuid.uuid4().hex
            rows.append({"quote_id": quote_id, "boutique_id": boutique_id, "pickup_id": pickup["pickup_id"],
                         "provider": provider, "courier_id": str(_field(quote, "courier_id")),
                         "courier_name": _field(quote, "courier_name"), "rate": _field(quote, "rate"), "cod": query.cod})
            options.append({"quote_id": quote_id, "courier_name": neutral(_field(quote, "courier_name")) or "Courier",
                            "rate": _field(quote, "rate"), "estimated_delivery_days": _field(quote, "estimated_delivery_days"),
                            "etd": _field(quote, "etd"), "mode": _field(quote, "mode"),
                            "cod_available": _field(quote, "cod_available"), "recommended": bool(_field(quote, "recommended"))})
        await self.repository.save_quotes(rows, older_than=utcnow() - timedelta(days=1))
        priced = [o for o in options if o["rate"] is not None]
        timed = [o for o in options if o["estimated_delivery_days"] is not None]
        partial = any(_field(r, "status") != "ok" for r in answer.get("providers") or [] if _field(r, "provider") in ready)
        return {"serviceable": bool(options), "pickup_id": pickup["pickup_id"], "pickup_postcode": pickup["postcode"],
                "delivery_postcode": query.delivery_postcode, "options": options,
                "cheapest_quote_id": priced[0]["quote_id"] if priced else None,
                "fastest_quote_id": min(timed, key=lambda o: o["estimated_delivery_days"])["quote_id"] if timed else None,
                "partial": partial, **await self.wallet.booking_brief(boutique_id)}

    # ================= Booking (charged) =================

    async def book(self, boutique_id: str, body: BookIn) -> Dict[str, Any]:
        quote = await self.repository.get_quote(body.quote_id)
        if quote is None or quote["boutique_id"] != boutique_id:
            raise ShipmentError(404, "No such courier option: compare couriers again")
        if quote["created_at"] < utcnow() - timedelta(seconds=QUOTE_TTL_SECONDS):
            raise ShipmentError(409, "This courier option has expired: compare couriers again")
        if body.payment == "cod" and not quote["cod"]:
            raise ShipmentError(409, "Compare couriers again for cash on delivery")
        provider = quote["provider"]
        try:
            pickup = await self.boutiques.booking_pickup(boutique_id, quote["pickup_id"])
        except PickupError as exc:
            raise ShipmentError(409, f"The pickup address cannot be used: {exc.message}") from exc
        if not pickup.get(PICKUP_KEY[provider]):
            raise ShipmentError(409, "This courier can no longer collect from that pickup address: compare couriers again")

        request = BookShipmentRequest(
            provider=provider, courier_id=quote["courier_id"], order_number=body.order_number,
            order_date=body.order_date or date.today(),
            pickup=ShipmentPickup(postcode=pickup["postcode"], **{PICKUP_KEY[provider]: pickup[PICKUP_KEY[provider]]}),
            customer=body.customer, items=body.items, payment=body.payment, weight=body.weight, length=body.length,
            breadth=body.breadth, height=body.height, shipping_charges=body.shipping_charges, discount=body.discount,
            reseller_name=body.reseller_name)
        # Paid from the wallet (when enabled): held now, settled by the status the booking ends in.
        try:
            charge = await self.wallet.hold_for_booking(boutique_id, quote["rate"], body.order_number)
        except WalletError as exc:
            raise ShipmentError(exc.status, exc.message) from exc
        try:
            shipment = await self.repository.insert_shipment({
                "boutique_id": boutique_id, "pickup_id": pickup["pickup_id"], "order_number": body.order_number,
                "provider": provider, "courier_id": quote["courier_id"], "courier_name": quote["courier_name"],
                "rate": quote["rate"], "payment": body.payment,
                "cod_amount": request.total if body.payment == "cod" else 0,
                "status": BOOKING, "status_at": utcnow(), "request": request.model_dump(mode="json")})
        except DuplicateOrderNumber as exc:
            await self.wallet.release(charge, f"Not sent: order number {body.order_number} was used already")
            raise ShipmentError(409, "A booking with this order number exists already: use a new number") from exc
        except Exception:
            await self.wallet.release(charge, f"Not sent: booking {body.order_number} could not be saved")
            raise
        await self.wallet.attach(charge, shipment["id"])

        try:
            booking = await self.partners.book(request)
        except HTTPException as exc:
            if exc.status_code < 500:
                # Refused on its input: nothing was booked or charged.
                shipment = await self._set(shipment, FAILED, neutral(_detail(exc)), problem=_detail(exc))
                raise ShipmentError(400, shipment["message"], shipment) from exc
            shipment = await self._unknown(shipment, _detail(exc))
            raise ShipmentError(502, shipment["message"], shipment) from exc
        except Exception as exc:  # the line dropped, a timeout: it may have gone through
            shipment = await self._unknown(shipment, describe_error(exc))
            raise ShipmentError(504, shipment["message"], shipment) from exc
        return await self._apply_booking(shipment, booking, follow_up=True)

    async def _unknown(self, shipment: Dict[str, Any], why: str) -> Dict[str, Any]:
        return await self._set(shipment, UNKNOWN, "No clear answer from the courier: the booking may have gone "
                                                  "through. Check it before booking again.", problem=why)

    async def _set(self, shipment: Dict[str, Any], status: str, message: str, **values) -> Dict[str, Any]:
        shipment = await self.repository.update_shipment(shipment["id"], {
            "status": status, "status_at": utcnow(), "message": message, **values})
        await self.wallet.on_shipment(shipment)
        return shipment

    async def _apply_booking(self, shipment: Dict[str, Any], booking: Dict[str, Any], follow_up: bool) -> Dict[str, Any]:
        values: Dict[str, Any] = {
            "response": {k: v for k, v in booking.items() if isinstance(v, (str, int, float, bool, type(None)))},
            "awb": booking.get("awb") or None,
            "provider_order_id": str(booking["provider_order_id"]) if booking.get("provider_order_id") else None,
            "shipment_id": str(booking["shipment_id"]) if booking.get("shipment_id") else None,
            "partner_tracking_url": booking.get("tracking_url") or None,
            "pickup_scheduled_date": booking.get("pickup_scheduled_date") or None,
        }
        if booking.get("courier_name"):
            values["courier_name"] = booking["courier_name"]
        if not booking.get("booked"):
            reason = str(booking.get("message") or "")
            reason = reason.split("not booked:", 1)[-1].strip() if "not booked:" in reason else reason
            return await self._set(shipment, NOT_BOOKED,
                                   "The courier did not accept the booking" + (f": {neutral(reason)}" if reason else "."),
                                   problem=booking.get("message"), **values)
        values.update(booked_at=utcnow())
        if shipment["provider"] == "shiprocket":
            values["pickup_requested"] = False
        if follow_up:
            values.update(await self._follow_up(shipment["provider"], booking))
        message = "Booked." + (" The courier has not been asked to collect it yet." if values.get("pickup_requested") is False else "")
        return await self._set(shipment, BOOKED, message, **values)

    async def _follow_up(self, provider: str, booking: Dict[str, Any]) -> Dict[str, Any]:
        """The pickup request (Shiprocket) and the label. Never undoes the booking."""
        try:
            extra = await asyncio.wait_for(self.partners.follow_up(provider, booking), AFTER_BOOKING_TIMEOUT_SECONDS)
        except Exception as exc:
            logger.warning("Pickup / label after booking %s failed: %s", booking.get("order_number"), describe_error(exc))
            return {"problem": f"Pickup request / label: {describe_error(exc)}"}
        found: Dict[str, Any] = {"label_url": extra.get("label_url"), "problem": extra.get("problem")}
        if extra.get("pickup_requested") is not None:
            found["pickup_requested"] = extra["pickup_requested"]
        if extra.get("pickup_scheduled_date") and not booking.get("pickup_scheduled_date"):
            found["pickup_scheduled_date"] = extra["pickup_scheduled_date"]
        return found

    # ================= After booking =================

    async def own(self, boutique_id: str, shipment_id: int) -> Dict[str, Any]:
        """The shipment, only if it is this boutique's: another boutique's is 'not found'."""
        shipment = await self.repository.get_shipment(shipment_id)
        if shipment is None or shipment["boutique_id"] != boutique_id:
            raise ShipmentError(404, "No such shipment for this boutique")
        return shipment

    async def list_shipments(self, boutique_id: str, order_number: Optional[str] = None) -> List[Dict[str, Any]]:
        return await self.repository.list_shipments(boutique_id, order_number=order_number)

    async def check(self, boutique_id: str, shipment_id: int) -> Dict[str, Any]:
        """Settle a booking whose answer never came, by asking the partner for our order number."""
        shipment = await self.own(boutique_id, shipment_id)
        grace = timedelta(seconds=NOT_FOUND_GRACE_SECONDS)
        stale = shipment["status"] == BOOKING and shipment["created_at"] < utcnow() - grace
        if shipment["status"] != UNKNOWN and not stale:
            raise ShipmentError(409, "Only a booking whose result is not known needs checking", shipment)
        try:
            found = await self.partners.find(shipment["provider"], shipment["order_number"], shipment["created_at"].date())
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        if found is None:
            if shipment["created_at"] > utcnow() - grace:
                raise ShipmentError(409, "The courier does not show this booking yet. Check again in a couple of "
                                         "minutes before booking again.", shipment)
            return await self._set(shipment, FAILED, "The courier has no booking with this number: nothing was "
                                                     "booked. You can book again.")
        return await self._apply_booking(shipment, {**found, "booked": bool(found.get("awb"))}, follow_up=False)

    async def cancel(self, boutique_id: str, shipment_id: int) -> Dict[str, Any]:
        shipment = await self.own(boutique_id, shipment_id)
        if shipment["status"] not in CANCELLABLE:
            raise ShipmentError(409, "Only a booking the courier has not collected yet can be cancelled", shipment)
        if shipment["provider"] == "ithink" and not shipment.get("awb"):
            return await self._set(shipment, CANCELLED, "Cancelled (nothing was booked with the courier).")
        if shipment["provider"] == "shiprocket" and not shipment.get("provider_order_id"):
            raise ShipmentError(409, "This booking cannot be cancelled from here: ask Scaleezy", shipment)
        try:
            ok, remark = await self.partners.cancel(shipment["provider"], shipment.get("awb"), shipment.get("provider_order_id"))
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        if not ok:
            raise ShipmentError(400, f"The courier did not cancel it: {neutral(remark) or 'no reason given'}", shipment)
        return await self._set(shipment, CANCELLED, neutral(remark) or "Cancelled.")

    async def request_pickup(self, boutique_id: str, shipment_id: int) -> Dict[str, Any]:
        shipment = await self.own(boutique_id, shipment_id)
        if shipment["provider"] != "shiprocket":
            raise ShipmentError(409, "This courier collects booked parcels without a request", shipment)
        if shipment["status"] != BOOKED or not shipment.get("shipment_id"):
            raise ShipmentError(409, "Only a booked parcel that has not been collected can get a pickup request", shipment)
        try:
            answer = await self.partners.request_pickup(shipment["shipment_id"])
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        if not answer.get("scheduled"):
            raise ShipmentError(400, f"The courier did not take the pickup request: "
                                     f"{neutral(answer.get('message')) or 'no reason given'}", shipment)
        return await self.repository.update_shipment(shipment["id"], {
            "pickup_requested": True, "message": "Pickup requested.",
            "pickup_scheduled_date": answer.get("pickup_scheduled_date") or shipment.get("pickup_scheduled_date")})

    async def label(self, boutique_id: str, shipment_id: int) -> bytes:
        """The label PDF itself (not the partner's link)."""
        shipment = await self.own(boutique_id, shipment_id)
        if not shipment.get("awb") or shipment["status"] not in LABEL_STATUSES:
            raise ShipmentError(409, "There is no label for this shipment", shipment)
        try:
            url = shipment.get("label_url") or await self.partners.label_url(
                shipment["provider"], shipment.get("awb"), shipment.get("shipment_id"))
            if not url:
                raise ValueError("no label link")
            if url != shipment.get("label_url"):
                await self.repository.update_shipment(shipment["id"], {"label_url": url})
            return await self.partners.download(url)
        except ShipmentError:
            raise
        except Exception as exc:
            raise ShipmentError(502, f"The label could not be fetched: {neutral(describe_error(exc))}", shipment) from exc

    async def refresh(self, boutique_id: str, ids: Optional[List[int]] = None) -> List[Dict[str, Any]]:
        """Ask the partners where this boutique's moving parcels are now. The shipments asked about,
        as they now stand (one partner failing leaves its own unchanged)."""
        moving = await self.repository.list_shipments(boutique_id, statuses=TRACKED, ids=ids)
        by_provider: Dict[str, List[Dict[str, Any]]] = {}
        for shipment in moving:
            if shipment.get("awb"):
                by_provider.setdefault(shipment["provider"], []).append(shipment)
        for provider, group in by_provider.items():
            try:
                readings = await self.partners.track(provider, [s["awb"] for s in group])
            except Exception as exc:
                logger.warning("Tracking %s for boutique %s failed: %s", provider, boutique_id, describe_error(exc))
                continue
            for shipment in group:
                reading = readings.get(shipment["awb"])
                if reading:
                    await self._apply_reading(shipment, reading)
        return await self.repository.list_shipments(boutique_id, ids=[s["id"] for s in moving]) if moving else []

    async def _apply_reading(self, shipment: Dict[str, Any], reading: Dict[str, Any]) -> None:
        values: Dict[str, Any] = {"tracked_at": utcnow(), "status_text": neutral(reading.get("text"))[:200] or None,
                                  "location": (reading.get("location") or None),
                                  "remark": neutral(reading.get("remark")) or None,
                                  "expected_delivery": (str(reading.get("expected") or "")[:10] or None)}
        status = to_inventory_status(reading.get("text"))
        if status and status != shipment["status"] and RANK.get(status, -1) >= RANK.get(shipment["status"], 0):
            values.update(status=status, status_at=partner_time(reading.get("time")))
        updated = await self.repository.update_shipment(shipment["id"], values)
        if "status" in values:
            await self.wallet.on_shipment(updated)

    # ================= What a courier can do after booking =================
    # Not every partner can do everything. When the boutique's courier cannot, the answer is a
    # 409 saying so in plain words, never the partner's name.

    async def manifest(self, boutique_id: str, shipment_id: int) -> bytes:
        """The handover sheet the courier signs at pickup, as a PDF."""
        shipment = await self.own(boutique_id, shipment_id)
        if not shipment.get("awb") or shipment["status"] not in LABEL_STATUSES:
            raise ShipmentError(409, "There is no handover sheet for this shipment", shipment)
        try:
            url = await self.partners.manifest_url(shipment["provider"], shipment.get("awb"), shipment.get("shipment_id"))
        except Exception as exc:
            raise ShipmentError(502, f"The handover sheet could not be fetched: {neutral(describe_error(exc))}", shipment) from exc
        if not url:
            raise ShipmentError(409, "This courier makes the handover sheet at pickup: the label is enough", shipment)
        try:
            return await self.partners.download(url)
        except Exception as exc:
            raise ShipmentError(502, f"The handover sheet could not be fetched: {neutral(describe_error(exc))}", shipment) from exc

    async def failed_delivery(self, boutique_id: str, shipment_id: int, body: FailedDeliveryIn) -> Dict[str, Any]:
        """After a failed delivery attempt: try again (on a day, maybe a corrected address or
        number), or send the parcel back to the boutique."""
        shipment = await self.own(boutique_id, shipment_id)
        if shipment["status"] != "FAILED_ATTEMPT":
            raise ShipmentError(409, "Only a parcel whose delivery failed can be retried or sent back", shipment)
        if shipment["provider"] != "ithink":
            raise ShipmentError(409, "This courier's failed deliveries are handled by Scaleezy: contact Scaleezy", shipment)
        try:
            ok, remark = await self.partners.failed_delivery(
                shipment["awb"], body.action, body.reattempt_date, (body.remark or "").strip() or None,
                body.phone, (body.address or "").strip() or None)
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        if not ok:
            raise ShipmentError(400, f"The courier did not take it: {neutral(remark) or 'no reason given'}", shipment)
        message = (f"Asked the courier to deliver again on {body.reattempt_date.isoformat()}."
                   if body.action == "reattempt" else "Asked the courier to send the parcel back to you.")
        return await self.repository.update_shipment(shipment["id"], {"message": message})

    async def change_address(self, boutique_id: str, shipment_id: int, customer: ShipmentAddress) -> Dict[str, Any]:
        """The customer's delivery address, before the courier collects the parcel."""
        shipment = await self.own(boutique_id, shipment_id)
        if shipment["status"] not in CANCELLABLE:
            raise ShipmentError(409, "The address can only change before the courier collects the parcel", shipment)
        if shipment["provider"] != "shiprocket" or not shipment.get("provider_order_id"):
            raise ShipmentError(409, "This courier cannot change the address after booking: cancel and book "
                                     "again with the new address", shipment)
        if customer.pincode != ((shipment.get("request") or {}).get("customer") or {}).get("pincode"):
            raise ShipmentError(409, "A new PIN code changes the courier and the price: cancel and book again", shipment)
        address = customer.model_dump()
        try:
            await self.partners.change_address(shipment["provider_order_id"], address)
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        request = dict(shipment.get("request") or {})
        request["customer"] = address
        return await self.repository.update_shipment(shipment["id"], {
            "request": request, "message": "Delivery address changed."})

    async def mark_paid(self, boutique_id: str, shipment_id: int) -> Dict[str, Any]:
        """The customer paid the boutique: the courier stops collecting cash on delivery."""
        shipment = await self.own(boutique_id, shipment_id)
        if shipment["payment"] != "cod":
            raise ShipmentError(409, "This shipment is prepaid already", shipment)
        if shipment["status"] not in LABEL_STATUSES:
            raise ShipmentError(409, "Only a parcel still on its way can be changed to prepaid", shipment)
        if shipment["provider"] != "ithink" or not shipment.get("awb"):
            raise ShipmentError(409, "This courier cannot stop collecting cash after booking: contact Scaleezy", shipment)
        try:
            await self.partners.mark_paid(shipment["awb"])
        except Exception as exc:
            raise ShipmentError(502, f"The courier could not be asked: {neutral(describe_error(exc))}", shipment) from exc
        return await self.repository.update_shipment(shipment["id"], {
            "payment": "prepaid", "cod_amount": 0, "message": "Changed to prepaid: the courier collects no cash."})

    # ================= Staff =================

    async def staff_list(self, boutique_id: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
        return await self.repository.list_shipments(boutique_id, statuses=[status] if status else None)

    async def remittance(self, day: date) -> Dict[str, Any]:
        """One day's COD payout from iThink, matched to boutiques by AWB: what each boutique's
        customers paid, against what their parcels were booked to collect."""
        try:
            answer = await self.partners.remittance(day)
        except Exception as exc:
            raise ShipmentError(502, f"iThink's remittance could not be fetched: {describe_error(exc)}") from exc
        paid = [row for row in answer["shipments"] if row.get("awb")]
        known = {s["awb"]: s for s in await self.repository.list_shipments(awbs=[r["awb"] for r in paid],
                                                                             limit=max(len(paid), 1))}
        boutiques: Dict[str, Dict[str, Any]] = {}
        unmatched = []
        for row in paid:
            shipment = known.get(row["awb"])
            if shipment is None:
                unmatched.append(row)
                continue
            entry = boutiques.setdefault(shipment["boutique_id"], {
                "boutique_id": shipment["boutique_id"], "boutique_name": shipment.get("boutique_name"),
                "parcels": 0, "amount": 0.0, "expected": 0.0})
            entry["parcels"] += 1
            entry["amount"] = round(entry["amount"] + float(row.get("amount") or 0), 2)
            entry["expected"] = round(entry["expected"] + float(shipment.get("cod_amount") or 0), 2)
        return {"date": day, "partner": "ithink", "remittances": answer["remittances"],
                "total_amount": round(sum(float(r.get("amount") or 0) for r in paid), 2),
                "boutiques": sorted(boutiques.values(), key=lambda b: -b["amount"]), "unmatched": unmatched}


shipment_service = ShipmentService()
