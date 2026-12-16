"""The shipping wallet (src/wallet_app): starting values and timings.

Amounts are whole paise. Everything in DEFAULTS can be changed while running
(PUT /staff/money/settings); a change is a new row with who made it, so the history stays.
The owner has not confirmed these amounts yet: they are proposals (PLAN-logistics.md, 13.8).
"""
from dataclasses import dataclass
from typing import Optional
from src.config.env_config import settings

DEFAULTS = {
    # Off: parcels book exactly as before, on our account, with no wallet. One wallet can be
    # switched on or off by itself (wallets.enforced), so one shop can try it first.
    "enabled": False,
    "margin_paise": 1000,                 # added to the partner's rate, until a price rule says otherwise
    "gst_percent": 18,                    # to confirm with the CA
    # Is GST in the partner's rate already? Yes: GST is added on our margin only, or shops would pay it twice.
    "ithink_rate_includes_gst": True,       # seen 11 Dec 2026: rate = (freight + 7.5% + COD fee) x 1.18, on every courier
    "shiprocket_rate_includes_gst": False,  # its answer does not say: check an invoice
    "auto_extra_limit_paise": 10000,      # after the first recharge; a new wallet has 0
    "absorb_cap_paise": 3000,             # a dearer courier than the one priced: we pay up to this
    "min_recharge_paise": 50000,
    "razorpay_fee_paid_by": "shop",       # shop: the wallet gets the payment less Razorpay's fee; scaleezy: all of it
    "low_wallet_paise": 20000,            # below this the shop is told to recharge
    "return_percent": 100,                # return charge when the partner's quote does not give one
    "cod_enabled": True,
    "cod_limit_paise": None,              # most cash one parcel may collect; None = no limit yet
    # Shops' and boutiques' pickup addresses are registered with the real couriers by themselves (src/store_app).
    "store_registration": False,
}

PRICE_VALID_MINUTES = 30          # a price shown at packing can be used this long
PRICE_REFRESH_HOURS = 24          # a parcel that waited longer is priced again
SCALEEZY_HOLD_HOURS = 24          # our account is empty this long: the shop's hold is released
REMIND_AFTER_DAYS = 3             # waiting for money this long: remind the owner
WEIGHT_DISPUTE_DAYS = 3
COD_LATE_DAYS = 10

# Booking safely (src/inventory_app/booking.py).
BOOK_TIMEOUT_SECONDS = 120.0      # no answer by then: we do not know, and ask
BOOKING_STALE_SECONDS = 5 * 60    # BOOKING for longer than any booking takes: the server stopped
NOT_FOUND_AFTER_SECONDS = 5 * 60  # only then is "the partner has no such order" believed
CHECK_FIRST_SECONDS = 30          # ask the partner after 30 s, then 1, 2, 4 ... minutes
CHECK_MAX_SECONDS = 30 * 60
UNCLEAR_ALERT_SECONDS = 60 * 60   # still unclear after an hour: staff are told
MAX_LOST_TRIES = 3                # sent this often without ever arriving: a person looks

# Our own partner accounts.
BALANCE_READ_SECONDS = 15 * 60
SPEND_AVERAGE_DAYS = 7
LOW_DAYS = 3
URGENT_DAYS = 1
NIGHTLY_HOUR_IST = 2

# How a partner says our account has no money. NOT yet seen in a real refusal: check the real
# words once, then correct this. A refusal that does not match goes to NEEDS_ATTENTION instead.
NO_BALANCE_WORDS = (r"(low|insufficient|not enough|in-?sufficient|less|negative)\s+(wallet\s+)?(balance|fund|credit)"
                    r"|(balance|fund|credit)s?\s+(is\s+|are\s+)?(low|insufficient|not\s+(enough|sufficient))"
                    r"|recharge\s+(your|the)|wallet\s+balance")

# ---------- Online recharges: ScaleEzy's own Razorpay account ----------

CURRENCY = "INR"
RAZORPAY_API_BASE = "https://api.razorpay.com/v1"
RAZORPAY_TIMEOUT_SECONDS = 20.0
RAZORPAY_CONNECT_TIMEOUT_SECONDS = 10.0

# What the shop or boutique sees on Razorpay's payment window.
CHECKOUT_NAME = "Scaleezy Logistics"
CHECKOUT_DESCRIPTION = "Shipping wallet recharge"
RECEIPT_PREFIX = "SCZW"           # our receipt number for a recharge: "SCZW-12"

# Background check of recharges Razorpay has not confirmed to us (no webhook, a closed tab):
# how long after creation to start asking, and for how long to keep asking.
RECHARGE_SYNC_MIN_AGE_SECONDS = 60
RECHARGE_SYNC_MAX_AGE_HOURS = 48

TEST_MODE, LIVE_MODE = "test", "live"


class RazorpayNotConfigured(Exception):
    """Online recharges are off on this server, and why (in words staff can act on)."""


@dataclass(frozen=True)
class RazorpayKeys:
    mode: str
    key_id: str
    key_secret: str


def is_play_money(mode: str) -> bool:
    """Test payments on the live server: they would pay for real parcels, so they are never taken (unless allowed)."""
    from src.config.security_config import security_config
    return mode == TEST_MODE and security_config.production and not settings.RAZORPAY_ALLOW_TEST_RECHARGES


def razorpay_keys(mode: Optional[str] = None) -> RazorpayKeys:
    """The keys of RAZORPAY_ENVIRONMENT, or of `mode`: a recharge is always asked about with the keys it was
    started with. On the live server test mode is refused, because test money would pay for real parcels."""
    chosen = (mode or settings.RAZORPAY_ENVIRONMENT or "").strip().lower()
    chosen = LIVE_MODE if chosen in ("prod", "production") else chosen
    if chosen not in (TEST_MODE, LIVE_MODE):
        raise RazorpayNotConfigured("Online recharges are off: set RAZORPAY_ENVIRONMENT to test or live on the server.")
    if mode is None and is_play_money(chosen):
        raise RazorpayNotConfigured(
            "Online recharges are off: this is the live server and Razorpay is in test mode, where payments are not real money. "
            "Set RAZORPAY_ENVIRONMENT=live with the live keys (or RAZORPAY_ALLOW_TEST_RECHARGES=true only to try it out).")
    name = "PROD" if chosen == LIVE_MODE else "TEST"
    key_id = (getattr(settings, f"RAZORPAY_{name}_KEY_ID") or "").strip()
    secret = getattr(settings, f"RAZORPAY_{name}_KEY_SECRET").get_secret_value().strip()
    if not key_id or not secret:
        raise RazorpayNotConfigured(f"Online recharges are off: set RAZORPAY_{name}_KEY_ID and RAZORPAY_{name}_KEY_SECRET on the server.")
    if not key_id.startswith(f"rzp_{chosen}_"):
        raise RazorpayNotConfigured(f"Online recharges are off: RAZORPAY_{name}_KEY_ID is not a {chosen} key (it must start with rzp_{chosen}_).")
    return RazorpayKeys(mode=chosen, key_id=key_id, key_secret=secret)


def webhook_secret() -> Optional[str]:
    return settings.RAZORPAY_WEBHOOK_SECRET.get_secret_value().strip() or None
