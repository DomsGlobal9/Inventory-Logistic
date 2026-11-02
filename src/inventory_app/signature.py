"""Checking that a parcel event really comes from Inventory.

Inventory signs each delivery with HMAC-SHA256 of "<x-inventory-timestamp>.<raw body>" using the
shared secret (INVENTORY_EVENTS_SECRET here, LOGISTICS_EVENTS_SECRET on their side). The signature
is accepted as hex or base64, with or without a "sha256=" / "v1=" prefix, and the timestamp as
Unix seconds, Unix milliseconds or ISO 8601.
"""
import base64
import hashlib
import hmac
import time
from datetime import datetime
from typing import Optional


class SignatureError(Exception):
    """The delivery is not signed by Inventory (or the signature is too old)."""


def _timestamp_seconds(raw: str) -> float:
    value = raw.strip()
    if value.isdigit():
        number = int(value)
        return number / 1000 if number > 10_000_000_000 else float(number)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError as exc:
        raise SignatureError("x-inventory-timestamp is not a time") from exc


def verify(secret: str, timestamp: Optional[str], body: bytes, signature: Optional[str], max_skew_seconds: float,
           now: Optional[float] = None) -> None:
    """Raise SignatureError unless `signature` is Inventory's signature of this body at this time."""
    if not timestamp or not signature:
        raise SignatureError("Missing x-inventory-timestamp or x-inventory-signature")
    sent_at = _timestamp_seconds(timestamp)
    if abs((now if now is not None else time.time()) - sent_at) > max_skew_seconds:
        raise SignatureError("x-inventory-timestamp is too far from our clock")

    digest = hmac.new(secret.encode(), timestamp.strip().encode() + b"." + body, hashlib.sha256).digest()
    given = signature.strip()
    for prefix in ("sha256=", "v1="):
        if given.lower().startswith(prefix):
            given = given[len(prefix):]
    if hmac.compare_digest(given.lower(), digest.hex()):
        return
    if hmac.compare_digest(given, base64.b64encode(digest).decode()):
        return
    raise SignatureError("x-inventory-signature does not match")
