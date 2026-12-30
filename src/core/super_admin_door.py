"""The private door for ScaleEzy Super Admin: /api/internal/superadmin/<what follows /api/v1/>.

Behind it are the same calls our own admin page makes, so nothing is written twice. In front of it is a signature
instead of a sign-in: Super Admin has already checked who the person is and what they may do, and names them here.
The signature follows the same rule as Inventory's and the Boutique's: change all of them or none.

Closed until SUPERADMIN_CONSOLE_KEY is set. From the internet it does not exist: Super Admin calls it inside the
server, never through Cloudflare. Our own sign-in and people (/auth), and what others sign for themselves, stay out.
"""
import hashlib
import hmac
import re
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import unquote

DOOR_PREFIX = "/api/internal/superadmin/"
MAX_AGE_SECONDS = 60
MAX_BODY_BYTES = 1024 * 1024
OWNER_ROLE, STAFF_ROLE = "owner", "staff"
_STAYS_OUT = re.compile(r"^(auth|razorpay)(/|$)|^inventory/events/?$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def expected(key: str, timestamp: str, method: str, path: str, query: str, actor: str, address: str, body: bytes) -> str:
    text = "\n".join((timestamp, method.upper(), path, query, actor, address, hashlib.sha256(body).hexdigest()))
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def read_actor(actor: str) -> Optional[Dict[str, Any]]:
    """"priya@scaleezy.com; name=Priya%20K; role=super_admin" as one of our own signed-in people."""
    first, *rest = (part.strip() for part in actor.split(";"))
    email = first.lower()
    if len(email) > 150 or not _EMAIL.match(email):
        return None
    said = dict(part.split("=", 1) for part in rest if "=" in part)
    name = " ".join(unquote(said.get("name", "")).split())[:100] or email.split("@")[0]
    role = OWNER_ROLE if said.get("role") == "super_admin" else STAFF_ROLE
    return {"id": f"superadmin:{email}", "email": email, "name": name, "role": role, "must_change_password": False}


def check(key: str, method: str, path: str, query: str, headers: Dict[str, str], body: bytes) -> Tuple[Optional[Dict[str, Any]], int, str, str]:
    """(the person, 0, "", "") for a genuine call; else (None, status, message, code)."""
    if "cf-ray" in headers or "cf-connecting-ip" in headers:
        return None, 404, "Not Found", "not_found"
    if not key:
        return None, 503, "The Super Admin connection is not switched on in Logistics.", "service_api_off"
    timestamp, actor = headers.get("x-console-timestamp", ""), headers.get("x-console-actor", "")
    if not re.fullmatch(r"[0-9]{1,12}", timestamp) or abs(time.time() - int(timestamp)) > MAX_AGE_SECONDS:
        return None, 401, "The request is too old, or has no time. Check the clock of both servers.", "bad_signature"
    want = expected(key, timestamp, method, path, query, actor, headers.get("x-console-address", ""), body)
    if not hmac.compare_digest(want.encode(), headers.get("x-console-signature", "").encode()):
        return None, 401, "The connection key is not right.", "bad_signature"
    person = read_actor(actor)
    if person is None:
        return None, 401, "The administrator is missing from the request.", "bad_signature"
    if _STAYS_OUT.match(path[len(DOOR_PREFIX):]):
        return None, 404, "Not Found", "not_found"
    return person, 0, "", ""
