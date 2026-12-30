"""Who may call the API, and how often (enforced by src/core/access_guard.py)."""
import logging
import os
import re
from dataclasses import dataclass, field
from typing import List, Pattern, Tuple
from src.config.env_config import settings

logger = logging.getLogger(__name__)

API_KEY_HEADER = "X-API-Key"
# A key is a shared secret: long and random (python -c "import secrets; print(secrets.token_urlsafe(48))").
MIN_API_KEY_LENGTH = 32
RATE_WINDOW_SECONDS = 60.0

# Everything under this prefix needs a key, except SIGNED_PATHS.
PROTECTED_PREFIX = "/api/v1/"
# Inventory's parcel events carry their own HMAC signature (src/inventory_app/signature.py)
# and Inventory cannot send our key, so these are checked there instead; they are still rate limited.
# Razorpay's webhook is signed with RAZORPAY_WEBHOOK_SECRET (src/wallet_app), likewise.
SIGNED_PATHS = {"/api/v1/inventory/events", "/api/v1/razorpay/webhook"}

# Signing in to the admin page (src/staff_app): nobody has a key or a sign-in yet. Limited by address.
SIGN_IN_PATHS = {("GET", "/api/v1/auth/state"), ("POST", "/api/v1/auth/login")}
SIGN_IN_PER_MINUTE = 30
# A person on the admin page: one screen asks for up to ten things at once. (Servers: RATE_LIMIT_PER_MINUTE.)
PERSON_PER_MINUTE = 400
# All a person may do before they have replaced the password we gave them.
NEW_PASSWORD_PREFIX = "/api/v1/auth/"

# Wallet money is added, taken and paid out here: only with a key from LOGISTICS_MONEY_KEYS,
# or by an owner who is signed in (staff may look).
MONEY_PREFIXES = ("/api/v1/staff/money/", "/api/v1/staff/wallets/")
# The one thing there that moves no money: staff say that a problem is settled.
STAFF_MAY = re.compile(r"^/api/v1/staff/money/issues/\d+/close/?$")

# Calls that spend money from a partner wallet: their own, much lower limit per key.
CHARGED_ENDPOINTS: List[Tuple[str, Pattern[str]]] = [
    ("POST", re.compile(r"^/api/v1/logistics/shipments/?$")),
    ("POST", re.compile(r"^/api/v1/shiprocket/courier/assign-awb/?$")),
    ("POST", re.compile(r"^/api/v1/ithink/orders/?$")),
    ("POST", re.compile(r"^/api/v1/inventory/parcels/[^/]+/book-again/?$")),
    ("POST", re.compile(r"^/api/v1/inventory/shops/[^/]+/parcels/[^/]+/(book|book-again|accept-price)/?$")),
    ("POST", re.compile(r"^/api/v1/boutiques/[^/]+/shipments/?$")),
]


def _split(raw: str) -> List[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _usable_keys(raw: str, name: str = "LOGISTICS_API_KEYS") -> List[str]:
    keys = []
    for key in _split(raw):
        if len(key) < MIN_API_KEY_LENGTH:
            # Never log the key itself.
            logger.error("Ignoring an API key in %s: shorter than %d characters", name, MIN_API_KEY_LENGTH)
            continue
        keys.append(key)
    return keys


@dataclass
class SecurityConfig:
    api_keys: List[str] = field(default_factory=list)
    money_keys: List[str] = field(default_factory=list)  # also good for every other call
    super_admin_key: str = ""  # empty: the door for ScaleEzy Super Admin is closed
    production: bool = False
    cors_origins: List[str] = field(default_factory=list)
    rate_per_minute: int = 1200
    booking_per_minute: int = 60
    events_per_minute: int = 300
    auth_failures_per_minute: int = 20

    @property
    def keys_required(self) -> bool:
        """Keys are checked when any are set, and always in production."""
        return bool(self.api_keys) or bool(self.money_keys) or self.production


def load() -> SecurityConfig:
    return SecurityConfig(
        api_keys=_usable_keys(settings.LOGISTICS_API_KEYS.get_secret_value()),
        money_keys=_usable_keys(settings.LOGISTICS_MONEY_KEYS.get_secret_value(), "LOGISTICS_MONEY_KEYS"),
        super_admin_key=next(iter(_usable_keys(settings.SUPERADMIN_CONSOLE_KEY.get_secret_value(), "SUPERADMIN_CONSOLE_KEY")), ""),
        production=settings.ENVIRONMENT.strip().lower() == "production" or bool(os.environ.get("RENDER")),
        cors_origins=_split(settings.CORS_ORIGINS),
        rate_per_minute=settings.RATE_LIMIT_PER_MINUTE,
        booking_per_minute=settings.BOOKING_RATE_LIMIT_PER_MINUTE,
        events_per_minute=settings.EVENTS_RATE_LIMIT_PER_MINUTE,
        auth_failures_per_minute=settings.AUTH_FAILURE_LIMIT_PER_MINUTE,
    )


security_config = load()
