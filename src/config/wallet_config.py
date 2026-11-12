# Boutiques' shipping wallets (src/wallet_app).
from dataclasses import dataclass
from typing import Optional
from src.config.env_config import settings

CURRENCY = "INR"

# Razorpay's own API. (RAZORPAY_API_URL in .env is not used: recharges need /orders, not /payments.)
RAZORPAY_API_BASE = "https://api.razorpay.com/v1"
RAZORPAY_TIMEOUT_SECONDS = 20.0
RAZORPAY_CONNECT_TIMEOUT_SECONDS = 10.0

# Razorpay takes at least Re 1 a payment. Above that we set no limit (Razorpay's own per-payment
# limit on the account still applies).
MIN_RECHARGE_PAISE = 100

# What the boutique sees on Razorpay's payment window.
CHECKOUT_NAME = "Scaleezy Logistics"
CHECKOUT_DESCRIPTION = "Shipping wallet recharge"
# Our receipt number for a recharge: "SCZW-12".
RECEIPT_PREFIX = "SCZW"

# Background check of recharges Razorpay has not confirmed to us (no webhook, a closed tab):
# how often, how long after creation to start asking, and for how long to keep asking.
RECHARGE_SYNC_SECONDS = 5 * 60
RECHARGE_SYNC_MIN_AGE_SECONDS = 60
RECHARGE_SYNC_MAX_AGE_HOURS = 48

TEST_MODE = "test"


class RazorpayNotConfigured(Exception):
    """Recharges are off on this server, and why (in words staff can act on)."""


@dataclass(frozen=True)
class RazorpayKeys:
    mode: str
    key_id: str
    key_secret: str


def razorpay_keys() -> RazorpayKeys:
    """The keys recharges use. Only the test pair for now: live keys are configured but not used."""
    mode = (settings.RAZORPAY_ENVIRONMENT or "").strip().lower()
    if mode != TEST_MODE:
        raise RazorpayNotConfigured(
            "Wallet recharges run in Razorpay test mode only for now: set RAZORPAY_ENVIRONMENT=test "
            "(live keys are not used yet).")
    key_id = (settings.RAZORPAY_TEST_KEY_ID or "").strip()
    secret = settings.RAZORPAY_TEST_KEY_SECRET.get_secret_value().strip()
    if not key_id or not secret:
        raise RazorpayNotConfigured("Wallet recharges are off: set RAZORPAY_TEST_KEY_ID and "
                                    "RAZORPAY_TEST_KEY_SECRET on the server.")
    return RazorpayKeys(mode=mode, key_id=key_id, key_secret=secret)


def webhook_secret() -> Optional[str]:
    secret = settings.RAZORPAY_WEBHOOK_SECRET.get_secret_value().strip()
    return secret or None
