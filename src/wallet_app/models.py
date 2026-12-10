"""Tables of the shipping wallet (created at startup, see src/core/db.py).

Money is whole paise. `wallets` holds today's totals; `wallet_entries` is the book behind them:
one line per movement, only ever added. The database itself refuses to change or delete a line.
A mistake is put right with another line.
"""
from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text,
    UniqueConstraint, event, text,
)
from sqlalchemy.schema import DDL
from src.core.db import metadata

When = lambda: DateTime(timezone=True)  # noqa: E731

wallets = Table(
    "wallets", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(200)),
    Column("balance_paise", BigInteger, nullable=False, default=0),
    Column("held_paise", BigInteger, nullable=False, default=0),
    Column("extra_limit_paise", BigInteger),       # None = automatic: 0, then the usual limit after a recharge
    Column("low_balance_paise", BigInteger),       # None = the usual line
    Column("enforced", Boolean),                   # None = follow the setting; else this wallet only
    Column("enforced_by", String(200)),            # added later: see ADDED_COLUMNS in src/core/db.py
    Column("enforced_at", When()),
    Column("first_recharge_at", When()),
    Column("cod_set_off_agreed_at", When()),       # the shop agreed that its debt is taken from COD money
    Column("cod_set_off_agreed_by", String(200)),
    Column("created_at", When(), nullable=False),
    Column("updated_at", When(), nullable=False),
)

# Who uses a wallet. A client with a shop and a boutique can share one.
wallet_owners = Table(
    "wallet_owners", metadata,
    Column("kind", String(10), primary_key=True),       # shop (Inventory's clientId) / boutique (the CRM's ID)
    Column("owner_id", String(100), primary_key=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Index("ix_wallet_owners_wallet", "wallet_id"),
)

wallet_entries = Table(
    "wallet_entries", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("kind", String(30), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),   # change of the balance (+ in, - out)
    Column("held_paise", BigInteger, nullable=False),     # change of the held money
    Column("balance_after", BigInteger, nullable=False),
    Column("held_after", BigInteger, nullable=False),
    Column("key", String(160), nullable=False, unique=True),  # the same thing can never land twice
    Column("ref_kind", String(10)),                       # parcel / shipment
    Column("ref_id", String(100)),
    Column("hold_id", Integer),
    Column("utr", String(60)),
    Column("reason", Text),
    Column("by", String(200), nullable=False),
    Column("created_at", When(), nullable=False),
    Index("ix_wallet_entries_wallet", "wallet_id", "id"),
    Index("ix_wallet_entries_ref", "ref_kind", "ref_id"),
)

# The price of one parcel: held, then charged or released. The price held is the price charged.
wallet_holds = Table(
    "wallet_holds", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("ref_kind", String(10), nullable=False),
    Column("ref_id", String(100), nullable=False),
    Column("state", String(10), nullable=False),          # HELD -> CHARGED or RELEASED
    Column("price_paise", BigInteger, nullable=False),    # what the shop pays, GST included
    Column("cost_paise", BigInteger, nullable=False),     # the partner's rate it was priced on (staff only)
    Column("margin_paise", BigInteger, nullable=False),
    Column("gst_paise", BigInteger, nullable=False),
    Column("return_paise", BigInteger, nullable=False, default=0),  # charged if it comes back undelivered
    Column("refunded_paise", BigInteger, nullable=False, default=0),
    Column("created_at", When(), nullable=False),
    Column("settled_at", When()),
    Index("ix_wallet_holds_ref", "ref_kind", "ref_id"),
    Index("uq_wallet_holds_live", "ref_kind", "ref_id", unique=True,
          postgresql_where=text("state = 'HELD'"), sqlite_where=text("state = 'HELD'")),
)

# Money paid into a wallet. By bank or UPI: the shop says so, and staff confirm it once they see it in the
# bank. Online: confirmed by Razorpay (see razorpay_recharges).
wallet_payins = Table(
    "wallet_payins", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("utr", String(60), nullable=False),
    Column("method", String(20), nullable=False),         # UPI / BANK / ONLINE (utr = Razorpay's payment ID)
    Column("state", String(10), nullable=False),          # PENDING -> CONFIRMED (-> REVERSED) or REJECTED
    Column("note", Text),
    Column("requested_by", String(200), nullable=False),
    Column("decided_by", String(200)),
    Column("decided_at", When()),
    Column("created_at", When(), nullable=False),
    Index("ix_wallet_payins_state", "state", "id"),
    # A bank reference counts once. One refused as mistyped can be entered again.
    Index("uq_wallet_payins_utr", "utr", unique=True,
          postgresql_where=text("state <> 'REJECTED'"), sqlite_where=text("state <> 'REJECTED'")),
)

# A recharge through Razorpay: one Razorpay order each. (Not called wallet_recharges: two versions of a
# table with that name were on their way to the live database at the same time.)
#   status: CREATED (waiting for payment) -> PAID (credited, once), or FAILED (Razorpay did not start it)
#   credited_via: checkout (the browser reported back), webhook, or sync (we asked Razorpay)
#   credited_paise: what went into the wallet. fee_paise is Razorpay's fee, GST (tax_paise) included.
razorpay_recharges = Table(
    "razorpay_recharges", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("owner_kind", String(10), nullable=False),     # who started it: shop / boutique
    Column("owner_id", String(100), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("mode", String(10), nullable=False),           # test / live: which Razorpay keys
    Column("status", String(20), nullable=False),
    Column("razorpay_order_id", String(40), unique=True),
    Column("razorpay_payment_id", String(40), unique=True),
    Column("credited_via", String(20)),
    Column("message", Text),
    Column("created_by", String(200)),
    Column("fee_paise", BigInteger),
    Column("tax_paise", BigInteger),
    Column("credited_paise", BigInteger),
    Column("taken_back_paise", BigInteger, nullable=False, default=0),  # refunded at Razorpay, a lost dispute, or by staff
    Column("refunds_checked_at", When()),                 # asked once after adding the money: was some refunded before?
    Column("payin_id", Integer, ForeignKey("wallet_payins.id")),
    Column("created_at", When(), nullable=False),
    Column("updated_at", When(), nullable=False),
    Column("paid_at", When()),
    Index("ix_razorpay_recharges_wallet", "wallet_id", "id"),
    Index("ix_razorpay_recharges_status", "status", "created_at"),
)

# Our margin, from a day on: for everyone (wallet_id empty) or one wallet. The newest started rule counts.
price_rules = Table(
    "price_rules", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id")),
    Column("margin_paise", BigInteger, nullable=False),
    Column("starts_at", When(), nullable=False),
    Column("by", String(200), nullable=False),
    Column("created_at", When(), nullable=False),
)

# Prices we showed (at packing, or a boutique's courier options), so the price shown is the price held.
price_quotes = Table(
    "price_quotes", metadata,
    Column("id", String(40), primary_key=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("price", JSON, nullable=False),
    Column("created_at", When(), nullable=False),
)

# Every change of a setting is a new row; the newest counts.
wallet_settings = Table(
    "wallet_settings", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(60), nullable=False),
    Column("value", JSON),
    Column("by", String(200), nullable=False),
    Column("created_at", When(), nullable=False),
)

# The courier found more weight: charged with the proof, and open to dispute for some days.
weight_charges = Table(
    "weight_charges", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    Column("hold_id", Integer, ForeignKey("wallet_holds.id"), nullable=False, unique=True),
    Column("ref_kind", String(10), nullable=False),
    Column("ref_id", String(100), nullable=False),
    Column("cost_paise", BigInteger, nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("packed_kg", String(20)),
    Column("charged_kg", String(20)),
    Column("proof_url", Text),
    Column("state", String(10), nullable=False),          # CHARGED -> DISPUTED -> WON / LOST
    Column("dispute_until", When(), nullable=False),
    Column("dispute_note", Text),
    Column("by", String(200), nullable=False),
    Column("created_at", When(), nullable=False),
    Column("decided_at", When()),
)

# Cash on delivery belongs to the shop, so it has its own book and never enters the wallet.
cod_entries = Table(
    "cod_entries", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("wallet_id", Integer, ForeignKey("wallets.id"), nullable=False),
    # EXPECTED, WITHDRAWN (not to be collected after all), RECEIVED (the partner paid us),
    # CLAIM (a lost parcel's goods, paid by the partner), PAID_OUT, SET_OFF (against a wallet debt)
    Column("kind", String(12), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),   # always positive
    Column("key", String(160), nullable=False, unique=True),
    Column("ref_kind", String(10)),
    Column("ref_id", String(100)),
    Column("bank_ref", String(60)),
    Column("note", Text),
    Column("by", String(200), nullable=False),
    Column("created_at", When(), nullable=False),
    Index("ix_cod_entries_wallet", "wallet_id", "id"),
    Index("ix_cod_entries_ref", "ref_kind", "ref_id"),
)

# What our own accounts hold, over time: read from the partner, or typed in by staff.
partner_balances = Table(
    "partner_balances", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account", String(20), nullable=False),        # shiprocket / ithink / bank
    Column("balance_paise", BigInteger, nullable=False),
    Column("rose", Boolean, nullable=False, default=False),  # money came in: waiting parcels are tried again
    Column("source", String(10), nullable=False),         # PARTNER / STAFF
    Column("note", Text),
    Column("by", String(200), nullable=False),
    Column("recorded_at", When(), nullable=False),
    Index("ix_partner_balances_account", "account", "id"),
)

# What staff have to look at. One open row per `key`.
staff_issues = Table(
    "staff_issues", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("kind", String(40), nullable=False),
    Column("key", String(160), nullable=False),
    Column("severity", String(10), nullable=False),       # info / warn / urgent
    Column("message", Text, nullable=False),
    Column("data", JSON),
    Column("state", String(10), nullable=False),          # OPEN / CLOSED
    Column("opened_at", When(), nullable=False),
    Column("updated_at", When(), nullable=False),
    Column("closed_at", When()),
    Column("closed_by", String(200)),
    Column("closed_note", Text),
    Index("uq_staff_issues_open", "key", unique=True,
          postgresql_where=text("state = 'OPEN'"), sqlite_where=text("state = 'OPEN'")),
)

# A job that must run once a day, whatever restarts in between.
job_runs = Table(
    "job_runs", metadata,
    Column("name", String(40), nullable=False),
    Column("day", String(10), nullable=False),
    Column("started_at", When(), nullable=False),
    UniqueConstraint("name", "day", name="uq_job_runs"),
)


def _never_change(table: Table) -> None:
    """The database refuses UPDATE and DELETE on a book, whoever asks."""
    name = table.name
    message = f"{name} is a book: add a new line instead"
    event.listen(table, "after_create", DDL(
        f"CREATE OR REPLACE FUNCTION {name}_is_a_book() RETURNS trigger LANGUAGE plpgsql AS "
        f"$$ BEGIN RAISE EXCEPTION '{message}'; END $$").execute_if(dialect="postgresql"))
    event.listen(table, "after_create", DDL(
        f"CREATE TRIGGER {name}_book BEFORE UPDATE OR DELETE ON {name} "
        f"FOR EACH ROW EXECUTE FUNCTION {name}_is_a_book()").execute_if(dialect="postgresql"))
    for action in ("UPDATE", "DELETE"):
        event.listen(table, "after_create", DDL(
            f"CREATE TRIGGER {name}_no_{action.lower()} BEFORE {action} ON {name} "
            f"BEGIN SELECT RAISE(ABORT, '{message}'); END").execute_if(dialect="sqlite"))


_never_change(wallet_entries)
_never_change(cod_entries)
