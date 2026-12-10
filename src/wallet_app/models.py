"""Tables for boutiques' shipping wallets (created at startup, see src/core/db.py).

Money is whole paise (BigInteger), never a float. A wallet has two amounts:
  available  what the boutique can spend now (a staff adjustment may take it below zero);
  held       set aside for bookings whose result is not known yet.
Every change to either is one row in wallet_transactions, written in the same database
transaction as the change, so the balances can always be rebuilt from the rows
(GET /staff/wallets/check does exactly that).
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text
from src.core.db import metadata
import src.boutique_app.models  # noqa: F401  (the boutiques table the wallets point at)

# One wallet per boutique, made the first time it is needed.
#   enabled: bookings are paid from the wallet. Off = bookings work as before, nothing charged.
boutique_wallets = Table(
    "boutique_wallets", metadata,
    Column("boutique_id", String(64), ForeignKey("boutiques.boutique_id"), primary_key=True),
    Column("enabled", Boolean, nullable=False, default=False),
    Column("available_paise", BigInteger, nullable=False, default=0),
    Column("held_paise", BigInteger, nullable=False, default=0),
    Column("enabled_by", String(200)),
    Column("enabled_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Every movement of money, never edited or deleted.
#   kind               RECHARGE (+available), HOLD (available → held), CAPTURE (held spent),
#                      RELEASE (held → available), REFUND (+available), ADJUSTMENT (±available, staff)
#   amount_paise       the movement's size (always positive)
#   *_change_paise     what it did to each amount; *_after_paise what each amount was after it
wallet_transactions = Table(
    "wallet_transactions", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("boutique_id", String(64), ForeignKey("boutiques.boutique_id"), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("available_change_paise", BigInteger, nullable=False),
    Column("held_change_paise", BigInteger, nullable=False),
    Column("available_after_paise", BigInteger, nullable=False),
    Column("held_after_paise", BigInteger, nullable=False),
    Column("charge_id", Integer),
    Column("shipment_id", Integer),
    Column("order_number", String(50)),
    Column("recharge_id", Integer),
    Column("razorpay_payment_id", String(40), unique=True),  # one payment is credited once, ever
    Column("note", Text),
    Column("by", String(200)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_wallet_transactions_boutique", "boutique_id", "id"),
)

# What one booking costs the boutique, and where that money is.
#   status: HELD (booking in flight or not known) → CAPTURED (booked) / RELEASED (not booked);
#           CAPTURED → REFUNDED (cancelled before collection).
#   shipment_id is filled in once the shipment row exists (the money is held first, so a
#   boutique without enough is refused before anything is saved or sent).
wallet_charges = Table(
    "wallet_charges", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("boutique_id", String(64), ForeignKey("boutiques.boutique_id"), nullable=False),
    Column("shipment_id", Integer, unique=True),
    Column("order_number", String(50), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("status", String(20), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Index("ix_wallet_charges_boutique_status", "boutique_id", "status"),
)

# A recharge through Razorpay: one Razorpay order each.
#   status: CREATED (waiting for payment) → PAID (credited, once).
#   credited_via: checkout (the browser reported back), webhook, or sync (we asked Razorpay).
#   amount_paise is what the boutique paid. Razorpay keeps its fee (GST included) out of it, so
#   the wallet gets credited_paise = amount_paise - fee_paise; tax_paise is the GST part of the fee.
#   The fee is the one Razorpay reports on the captured payment, never a rate of our own.
#   The three were added later: see ADDED_COLUMNS in src/core/db.py.
wallet_recharges = Table(
    "wallet_recharges", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("boutique_id", String(64), ForeignKey("boutiques.boutique_id"), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("mode", String(10), nullable=False),              # test / live: which Razorpay keys
    Column("status", String(20), nullable=False),
    Column("razorpay_order_id", String(40), unique=True),
    Column("razorpay_payment_id", String(40), unique=True),
    Column("credited_via", String(20)),
    Column("message", Text),
    Column("created_by", String(200)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("paid_at", DateTime(timezone=True)),
    Column("fee_paise", BigInteger),
    Column("tax_paise", BigInteger),
    Column("credited_paise", BigInteger),
    Index("ix_wallet_recharges_boutique", "boutique_id", "id"),
    Index("ix_wallet_recharges_status", "status", "created_at"),
)
