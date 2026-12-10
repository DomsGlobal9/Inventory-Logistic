"""The shipping wallet (src/wallet_app): starting values and timings.

Amounts are whole paise. Everything in DEFAULTS can be changed while running
(PUT /staff/money/settings); a change is a new row with who made it, so the history stays.
The owner has not confirmed these amounts yet: they are proposals (PLAN-logistics.md, 13.8).
"""

DEFAULTS = {
    # Off: parcels book exactly as before, on our account, with no wallet. One wallet can be
    # switched on or off by itself (wallets.enforced), so one shop can try it first.
    "enabled": False,
    "margin_paise": 1000,                 # added to the partner's rate, until a price rule says otherwise
    "gst_percent": 18,                    # to confirm with the CA
    "partner_rate_includes_gst": False,   # True: GST is added on our margin only
    "auto_extra_limit_paise": 10000,      # after the first recharge; a new wallet has 0
    "absorb_cap_paise": 3000,             # a dearer courier than the one priced: we pay up to this
    "min_recharge_paise": 50000,
    "low_wallet_paise": 20000,            # below this the shop is told to recharge
    "return_percent": 100,                # return charge when the partner's quote does not give one
    "cod_enabled": True,
    "cod_limit_paise": None,              # most cash one parcel may collect; None = no limit yet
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
