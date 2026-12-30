"""API key check and rate limits for every /api/v1 request.

- A key is required (X-API-Key, or Authorization: Bearer <key>) whenever LOGISTICS_API_KEYS
  is set, and always in production. Production with no key configured refuses every call
  (503) rather than running open. Development with no key set is open and unlimited, as
  before, so local work and the offline tests are unaffected.
- Inventory's parcel events (SIGNED_PATHS) are signed with their own secret and checked by
  the inventory app; they skip the key but are rate limited by caller address.
- Wallet money (/staff/money/..., /staff/wallets/...) needs a key from LOGISTICS_MONEY_KEYS: the keys shops' and
  boutiques' servers hold cannot add money to a wallet.
- People on the admin page sign in (src/staff_app) and send their sign-in as Authorization: Bearer. Owners may
  do everything, staff everything but change wallet money. Whatever they send as `by` is replaced by who they
  are, so nobody can sign with another name.
- ScaleEzy Super Admin comes through its own signed door (src/core/super_admin_door.py) as a person: its super
  admins are owners here, the others staff.
- Limits per minute: every call per key; charged calls (booking) far lower per key; wrong
  keys per address, so a key cannot be guessed by trying many.
- The root health check and the API docs stay open; they hold nothing secret.

Keys are compared in constant time and never logged: logs name a key by a short hash.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import math
from typing import Any, Dict, Optional
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from src.config.security_config import (
    API_KEY_HEADER, CHARGED_ENDPOINTS, MONEY_PREFIXES, NEW_PASSWORD_PREFIX, PROTECTED_PREFIX, RATE_WINDOW_SECONDS, SIGN_IN_PATHS, STAFF_MAY,
    PERSON_PER_MINUTE, SIGN_IN_PER_MINUTE, SIGNED_PATHS, SecurityConfig, security_config,
)
from src.core import super_admin_door
from src.core.rate_limit import RateLimiter
from src.staff_app.passwords import TOKEN_PREFIX
from src.staff_app.services import OWNER, signature, staff_service

logger = logging.getLogger(__name__)


def key_id(key: str) -> str:
    """A name for a key that is safe to log and to count under."""
    return "key:" + hashlib.sha256(key.encode()).hexdigest()[:12]


def _header(scope: Scope, name: str) -> str:
    wanted = name.lower().encode()
    for raw_name, raw_value in scope.get("headers") or []:
        if raw_name.lower() == wanted:
            return raw_value.decode("latin-1").strip()
    return ""


def client_ip(scope: Scope) -> str:
    """The caller's address. Behind our proxy it is the last X-Forwarded-For entry
    (the one the proxy added; earlier entries are whatever the caller sent)."""
    forwarded = _header(scope, "x-forwarded-for")
    if forwarded:
        candidate = forwarded.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    client = scope.get("client")
    return client[0] if client else "unknown"


def presented_key(scope: Scope) -> str:
    key = _header(scope, API_KEY_HEADER)
    if key:
        return key
    auth = _header(scope, "authorization")
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return ""


def _is_charged(method: str, path: str) -> bool:
    return any(method == m and pattern.match(path) for m, pattern in CHARGED_ENDPOINTS)


def _refuse(status: int, detail: str, retry_after: Optional[float] = None) -> JSONResponse:
    headers = {}
    if retry_after is not None:
        headers["Retry-After"] = str(max(1, math.ceil(retry_after)))
    if status == 401:
        headers["WWW-Authenticate"] = f'ApiKey header="{API_KEY_HEADER}"'
    return JSONResponse({"detail": detail}, status_code=status, headers=headers)


def _money(path: str) -> bool:
    return (path.rstrip("/") + "/").startswith(MONEY_PREFIXES)


async def _signed_with(name: str, path: str, receive: Receive) -> Receive:
    """The request with `by` in its JSON body replaced by the person who is signed in. Added only on the staff
    calls, which ask for it: elsewhere a body may go on to a courier as it is."""
    body, more = b"", True
    while more:
        message = await receive()
        if message["type"] != "http.request":
            return _once(message, receive)
        body += message.get("body", b"")
        more = message.get("more_body", False)
    try:
        data = json.loads(body)
        if isinstance(data, dict) and ("by" in data or path.startswith("/api/v1/staff/")):
            body = json.dumps({**data, "by": name}).encode()
    except ValueError:
        pass  # not JSON: the route says so
    return _once({"type": "http.request", "body": body, "more_body": False}, receive)


def _once(message: Dict[str, Any], then: Receive) -> Receive:
    waiting = [message]

    async def receive() -> Dict[str, Any]:
        return waiting.pop() if waiting else await then()
    return receive


class AccessGuard:
    """Pure ASGI middleware, so streaming responses and background tasks pass through untouched."""

    def __init__(self, app: ASGIApp, config: Optional[SecurityConfig] = None):
        self.app = app
        self.config = config or security_config
        self.general = RateLimiter(self.config.rate_per_minute, RATE_WINDOW_SECONDS)
        self.booking = RateLimiter(self.config.booking_per_minute, RATE_WINDOW_SECONDS)
        self.events = RateLimiter(self.config.events_per_minute, RATE_WINDOW_SECONDS)
        self.auth_failures = RateLimiter(self.config.auth_failures_per_minute, RATE_WINDOW_SECONDS)
        self.people = RateLimiter(PERSON_PER_MINUTE, RATE_WINDOW_SECONDS)
        self.sign_ins = RateLimiter(SIGN_IN_PER_MINUTE, RATE_WINDOW_SECONDS)
        if self.config.production and not self.config.api_keys:
            logger.error("LOGISTICS_API_KEYS is not set (or every key is too short). In production every "
                         "/api/v1 call is refused until it is set.")
        elif not self.config.keys_required:
            logger.warning("LOGISTICS_API_KEYS is not set: the API is open (development only).")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method, path = scope["method"].upper(), scope["path"]
        if path.startswith(super_admin_door.DOOR_PREFIX):
            await self.super_admin(method, path, scope, receive, send)
            return
        if path.startswith(PROTECTED_PREFIX) and method != "OPTIONS" and presented_key(scope).startswith(TOKEN_PREFIX):
            refusal = await self.check_person(method, path, scope)
            if refusal is None and method != "GET" and not path.startswith(NEW_PASSWORD_PREFIX):
                receive = await _signed_with(signature(scope["state"]["staff"]), path, receive)
        else:
            refusal = self.check(method, path, scope)
        if refusal is not None:
            await refusal(scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def super_admin(self, method: str, path: str, scope: Scope, receive: Receive, send: Send) -> None:
        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return  # gone before it finished asking
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > super_admin_door.MAX_BODY_BYTES:
                await _refuse(413, "The request is too big.")(scope, receive, send)
                return
        headers = {name.decode("latin-1").lower(): value.decode("latin-1").strip() for name, value in scope.get("headers") or []}
        person, status, detail, code = super_admin_door.check(
            self.config.super_admin_key, method, path, (scope.get("query_string") or b"").decode("latin-1"), headers, body)
        if person is None:
            await JSONResponse({"detail": detail, "code": code}, status_code=status)(scope, receive, send)
            return
        rest = path[len(super_admin_door.DOOR_PREFIX):]
        if rest.rstrip("/") == "ping":
            await JSONResponse({"module": "logistics", "version": 1})(scope, receive, send)
            return
        inside = PROTECTED_PREFIX + rest
        refusal = self.check_allowed(method, inside, person)
        if refusal is not None:
            await refusal(scope, receive, send)
            return
        # The routes see their own address, as if the person had called it from our admin page.
        raw = (scope.get("raw_path") or b"").replace(super_admin_door.DOOR_PREFIX.encode(), PROTECTED_PREFIX.encode(), 1)
        scope = {**scope, "path": inside, "raw_path": raw or inside.encode(), "state": {**(scope.get("state") or {}), "staff": person}}
        whole = _once({"type": "http.request", "body": body, "more_body": False}, receive)
        await self.app(scope, whole if method == "GET" else await _signed_with(signature(person), inside, whole), send)

    async def check_person(self, method: str, path: str, scope: Scope) -> Optional[JSONResponse]:
        """The same for someone signed in to the admin page. They are put into request.state.staff."""
        ip = client_ip(scope)
        try:
            person = await staff_service.who(presented_key(scope))
        except Exception:
            logger.exception("A sign-in could not be checked")
            return _refuse(503, "Your sign-in could not be checked just now. Try again in a minute.")
        if person is None:
            wait = self.auth_failures.hit(f"ip:{ip}")
            return self._too_many(wait, path, f"ip:{ip}") if wait else _refuse(401, "Your sign-in has ended. Please sign in again.")
        if person["must_change_password"] and not path.startswith(NEW_PASSWORD_PREFIX):
            return _refuse(403, "Choose your own password first.")
        scope.setdefault("state", {})["staff"] = person
        return self.check_allowed(method, path, person)

    def check_allowed(self, method: str, path: str, person: Dict[str, Any]) -> Optional[JSONResponse]:
        """What this person may do here, and how often."""
        if _money(path) and method != "GET" and person["role"] != OWNER and not STAFF_MAY.match(path):
            logger.warning("Refused %s %s: %s is not an owner", method, path, person["email"])
            return _refuse(403, "Only an owner can change wallet money. Ask an owner to do this.")
        return self._limits(method, path, f"staff:{person['id']}", self.people)

    def check(self, method: str, path: str, scope: Scope) -> Optional[JSONResponse]:
        """None to let the request through, or the response that refuses it."""
        if not path.startswith(PROTECTED_PREFIX) or method == "OPTIONS":
            return None  # health check, docs, CORS preflight

        ip = client_ip(scope)
        if (method, path.rstrip("/")) in SIGN_IN_PATHS:
            wait = self.sign_ins.hit(f"ip:{ip}")
            return self._too_many(wait, path, f"ip:{ip}") if wait else None
        if path.rstrip("/") in SIGNED_PATHS:
            wait = self.events.hit(f"ip:{ip}")
            return self._too_many(wait, path, f"ip:{ip}") if wait else None

        if self.config.keys_required:
            if not self.config.api_keys and not self.config.money_keys:
                return _refuse(503, "The API is not configured: LOGISTICS_API_KEYS is not set on the server.")
            presented = presented_key(scope)
            money = self._in(self.config.money_keys, presented)
            if not presented or not (self._in(self.config.api_keys, presented) | money):
                wait = self.auth_failures.hit(f"ip:{ip}")
                if wait:
                    return self._too_many(wait, path, f"ip:{ip}")
                logger.warning("Refused %s %s from %s: %s", method, path, ip,
                               "no API key" if not presented else "unknown API key")
                return _refuse(401, f"Missing or invalid API key. Send it in the {API_KEY_HEADER} header.")
            caller = key_id(presented)
            if _money(path) and not money:
                logger.warning("Refused %s %s: %s may not move money", method, path, caller)
                return _refuse(403, "This key may not use the staff money calls. They need a key from LOGISTICS_MONEY_KEYS.")
        else:
            return None  # development without keys: open and unlimited, exactly as before

        return self._limits(method, path, caller)

    def _limits(self, method: str, path: str, caller: str, general: Optional[RateLimiter] = None) -> Optional[JSONResponse]:
        wait = (general or self.general).hit(caller)
        if wait:
            return self._too_many(wait, path, caller)
        if _is_charged(method, path):
            wait = self.booking.hit(caller)
            if wait:
                return self._too_many(wait, path, caller, booking=True)
        return None

    @staticmethod
    def _in(keys: list, presented: str) -> bool:
        # Check every key (no early exit), each in constant time.
        matched = False
        for key in keys:
            matched |= hmac.compare_digest(presented.encode(), key.encode())
        return matched

    @staticmethod
    def _too_many(wait: float, path: str, caller: str, booking: bool = False) -> JSONResponse:
        logger.warning("Rate limit%s hit by %s on %s", " (booking)" if booking else "", caller, path)
        what = "booking calls" if booking else "requests"
        return _refuse(429, f"Too many {what}. Try again in {max(1, math.ceil(wait))} seconds.", retry_after=wait)
