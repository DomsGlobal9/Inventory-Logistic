"""Tables for booking a parcel safely. New tables beside inventory_parcels, because there is no
migration tool: create_all adds tables, never columns."""
from sqlalchemy import JSON, BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Table, Text
from src.core.db import metadata

# Every time we ask a partner to book, saved BEFORE the call. So after a timeout or a restart we know
# whom to ask, and under which number.
#   state: SENT -> BOOKED
#               -> REFUSED   (a clear no, and nothing is left at the partner)
#               -> LEFTOVER  (a clear no to the courier, but the partner still has the order: cancel it first)
#               -> NOT_FOUND (no answer, and the partner does not have it)
booking_attempts = Table(
    "booking_attempts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("parcel_id", String(100), ForeignKey("inventory_parcels.parcel_id"), nullable=False),
    Column("round", Integer, nullable=False),              # a new round each time a person books again
    # What the partner knows it by. Inventory's dispatch numbers start again in every shop and all
    # shops share our one account, so this is our own and is never used twice.
    Column("order_number", String(50), nullable=False, unique=True),
    Column("provider", String(30), nullable=False),
    Column("courier_id", String(60), nullable=False),
    Column("courier_name", String(120)),
    Column("rate", Float),
    Column("cost_paise", BigInteger, nullable=False),
    Column("state", String(10), nullable=False),
    Column("no_balance", Boolean, nullable=False, default=False),  # refused because OUR account is empty
    Column("message", Text),
    Column("awb", String(60)),
    Column("provider_order_id", String(60)),
    Column("shipment_id", String(60)),
    Column("tracking_url", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("settled_at", DateTime(timezone=True)),
    Index("ix_booking_attempts_parcel", "parcel_id", "id"),
    Index("ix_booking_attempts_state", "state", "created_at"),
)

# What booking knows about a parcel beyond inventory_parcels. Made when its first booking starts.
parcel_bookings = Table(
    "parcel_bookings", metadata,
    Column("parcel_id", String(100), ForeignKey("inventory_parcels.parcel_id"), primary_key=True),
    Column("round", Integer, nullable=False, default=1),
    Column("shop_message", Text),                          # for the shop: plain words, no partner named
    Column("price", JSON),                                 # the price shown, in paise (src/wallet_app/rules.py)
    Column("priced_at", DateTime(timezone=True)),
    Column("price_changed", Boolean, nullable=False, default=False),  # it went up while waiting: the shop must accept
    Column("extra_approved", Boolean, nullable=False, default=False),  # staff allowed more than the cap we absorb
    Column("waiting_since", DateTime(timezone=True)),
    Column("check_at", DateTime(timezone=True)),           # UNKNOWN: when to ask the partner next
    Column("checks", Integer, nullable=False, default=0),
    Column("cod_paise", BigInteger, nullable=False, default=0),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Every status, with its time: the tracking timeline.
parcel_history = Table(
    "parcel_history", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("parcel_id", String(100), ForeignKey("inventory_parcels.parcel_id"), nullable=False),
    Column("status", String(30), nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("note", Text),
    Column("by", String(200)),
    Index("ix_parcel_history_parcel", "parcel_id", "id"),
)
