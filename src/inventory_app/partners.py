"""What the Inventory integration needs from each partner beyond quotes and booking:
the label and pickup right after booking, where a parcel is now, and the partners'
status wording translated into Inventory's statuses."""
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from src.config.inventory_config import ITHINK_LABEL_PAGE_SIZE
from src.ithink_app.ithink_orders_app.services import ithink_orders_service
from src.ithink_app.ithink_shipping_app.schemas import LabelOptions
from src.ithink_app.ithink_shipping_app.services import ithink_shipping_service
from src.shiprocket_app.shiprocket_courier_app.services import shiprocket_courier_service

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


def describe_error(exc: Exception) -> str:
    """One readable line from any partner error (HTTPException details can be dicts), with the fields
    the partner says are wrong: "Oops! Invalid Data." alone helps nobody."""
    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            errors = detail.get("errors")
            fields = "; ".join(" ".join(map(str, e)) if isinstance(e, list) else str(e) for e in errors.values()) if isinstance(errors, dict) else ""
            detail = " ".join(str(part) for part in (detail.get("message"), fields) if part) or detail
        return str(detail)
    return getattr(exc, "message", None) or str(exc) or exc.__class__.__name__


_PARTNER_WORDS = re.compile(r"\b(shiprocket|ithink(\s*logistics)?)\b", re.IGNORECASE)


def neutral(text: Optional[str]) -> str:
    """A partner's message, with no partner named in it (shops and boutiques do not deal with them)."""
    return _PARTNER_WORDS.sub("the courier partner", str(text or "")).strip()


def names_a_partner(text: Optional[str]) -> bool:
    """For links too, where the name is part of an address (shiprocket.co, ithinklogistics.co.in)."""
    return any(word in str(text or "").lower() for word in ("shiprocket", "ithink"))


# ---------- After booking: pickup and label ----------

async def after_booking(provider: str, booking: Dict[str, Any], request_pickup: bool = True) -> Dict[str, Any]:
    """Request the pickup (Shiprocket) and fetch the label. Never raises: a missing label is reported in `problem`.

    `pickup_requested` is True / False when a Shiprocket pickup was asked for, None otherwise
    (iThink schedules the pickup with the booking itself)."""
    result: Dict[str, Any] = {"label_url": None, "problem": None, "pickup_requested": None, "pickup_scheduled_date": None}
    try:
        if provider == "shiprocket" and booking.get("shipment_id"):
            shipment_id = int(booking["shipment_id"])
            if request_pickup:
                try:
                    pickup = await shiprocket_courier_service.generate_pickup(shipment_id)
                    result["pickup_requested"] = bool(pickup.get("scheduled"))
                    result["pickup_scheduled_date"] = pickup.get("pickup_scheduled_date")
                except Exception as exc:  # the parcel is booked either way; the pickup can be requested again
                    result["pickup_requested"] = False
                    logger.warning("Shiprocket pickup request for shipment %s failed: %s", shipment_id, describe_error(exc))
            label = await shiprocket_courier_service.generate_label(shipment_id)
            result["label_url"] = label.get("label_url")
        elif provider == "ithink" and booking.get("awb"):
            label = await ithink_shipping_service.get_document(
                "label", [booking["awb"]], LabelOptions(page_size=ITHINK_LABEL_PAGE_SIZE))
            result["label_url"] = label.get("file_url")
    except Exception as exc:
        result["problem"] = f"Booked, but the label could not be fetched: {describe_error(exc)}"
    if result["label_url"] and not str(result["label_url"]).startswith("https://"):
        result["problem"] = f"Booked, but the partner's label link is not https: {result['label_url']}"
        result["label_url"] = None
    return result


# ---------- Where is it now ----------

async def track(provider: str, awbs: List[str]) -> Dict[str, Dict[str, Any]]:
    """{awb: {"text": partner status wording, "time": when, as the partner wrote it}}. Raises on partner errors."""
    found: Dict[str, Dict[str, Any]] = {}
    if provider == "shiprocket":
        for awb in awbs:
            data = await shiprocket_courier_service.track_awb(awb)
            if data.get("current_status"):
                found[awb] = {"text": data["current_status"], "time": data.get("status_time")}
    elif provider == "ithink":
        for start in range(0, len(awbs), 10):  # iThink tracks at most 10 AWBs per call
            result = await ithink_orders_service.track(awbs[start:start + 10])
            for shipment in result.get("shipments", []):
                if not shipment.get("found"):
                    continue
                scan = shipment.get("last_scan") or {}
                text = shipment.get("current_status") or scan.get("status")
                if text:
                    found[shipment["awb"]] = {"text": text, "time": scan.get("date_time") or shipment.get("delivery_date")}
    return found


# Checked in this order: "RTO delivered" before "delivered", "undelivered" before "delivered", ...
_STATUS_RULES = [
    ("RTO_DELIVERED", r"\brto\b.*\bdelivered\b|returned to (origin|shipper|seller)|\brto\b.*\breceived\b"),
    ("RTO_INITIATED", r"\brto\b|return to origin|returning to"),
    ("CANCELLED", r"cancel"),
    ("LOST", r"\blost\b|\bdamaged\b|destroyed"),
    ("FAILED_ATTEMPT", r"undelivered|not delivered|delivery attempt|failed|\bndr\b|attempted|customer (not available|refused)"),
    ("OUT_FOR_DELIVERY", r"out for delivery|\bofd\b"),
    ("DELIVERED", r"\bdelivered\b"),
    ("PICKED_UP", r"picked up|pickup done|pickup completed|\bshipped\b"),
    ("IN_TRANSIT", r"in transit|in-transit|reached|arrived|dispatched|departed|connected|at hub|misrouted|delayed"),
]
# Before the courier collects: nothing new to tell Inventory (the parcel is still BOOKED).
_NOT_YET = re.compile(r"manifest|pickup (scheduled|generated|queued|pending|rescheduled|exception|error)|out for pickup|"
                      r"not picked|awb assigned|label generated|ready to ship|\bnew\b|pending|booked", re.IGNORECASE)


def to_inventory_status(text: Optional[str]) -> Optional[str]:
    """A partner's status wording → one of Inventory's statuses, or None when nothing changed for Inventory."""
    if not text:
        return None
    lowered = text.strip().lower()
    if _NOT_YET.search(lowered) and not re.search(r"\brto\b|cancel|lost", lowered):
        return None
    for status, pattern in _STATUS_RULES:
        if re.search(pattern, lowered):
            return status
    return None


_TIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d %b %Y %H:%M",
                 "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d")


def partner_time(text: Optional[str], now: Optional[datetime] = None) -> datetime:
    """When a scan happened. Partners write Indian time without a zone. Never later than now
    (Inventory refuses a time in the future); unreadable → now."""
    now = now or datetime.now(timezone.utc)
    if text:
        value = text.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            parsed = parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)
            return min(parsed.astimezone(timezone.utc), now)
        except ValueError:
            pass
        for fmt in _TIME_FORMATS:
            try:
                return min(datetime.strptime(value, fmt).replace(tzinfo=IST).astimezone(timezone.utc), now)
            except ValueError:
                continue
    return now
