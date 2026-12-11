"""Tables for shops' stores (created at startup, see src/core/db.py).

inventory_pickups (src/inventory_app/models.py) stays the one link booking reads: which partner addresses a store
ships from. It is written here when an address is ready, or by hand by staff."""
from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, Table, Text
from src.core.db import metadata

# A store as Inventory names it. Its row is locked while its addresses change.
stores = Table(
    "inventory_stores", metadata,
    Column("client_id", String(100), primary_key=True),
    Column("location_id", String(100), primary_key=True),
    Column("name", String(200)),
    Column("closed", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Every address a store has had. The partners cannot change one, so a new address is a new row.
#   status: VERIFYING (not usable yet) -> READY (a partner can collect from it) -> RETIRED (replaced, or the store closed)
store_addresses = Table(
    "inventory_store_addresses", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_id", String(100), nullable=False),
    Column("location_id", String(100), nullable=False),
    Column("contact_name", String(100), nullable=False),
    Column("phone", String(10), nullable=False),
    Column("email", String(254), nullable=False),
    Column("given", Text, nullable=False),            # the address as it was typed
    Column("address", String(80), nullable=False),    # the same in the two lines couriers take
    Column("address_2", String(80)),
    Column("city", String(30), nullable=False),
    Column("state", String(50), nullable=False),
    Column("pincode", String(6), nullable=False),
    Column("status", String(20), nullable=False),
    Column("by_hand", Boolean, nullable=False, default=False),  # staff linked it: never registered by itself
    Column("problem", Text),                          # staff only: what a partner refused
    Column("ask_shop", Text),                         # staff ask the shop to correct something: what the shop reads
    Column("shiprocket_location", String(100)),
    Column("shiprocket_phone_verified", Boolean, nullable=False, default=False),
    Column("ithink_warehouse_id", Integer),
    Column("ithink_status", String(20)),              # pending / approved
    Column("ithink_checked_at", DateTime(timezone=True)),
    Column("tries", Integer, nullable=False, default=0),
    Column("retry_at", DateTime(timezone=True)),      # ask the partners again by ourselves then
    Column("busy_until", DateTime(timezone=True)),    # someone is registering it now
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("ready_at", DateTime(timezone=True)),
    Column("retired_at", DateTime(timezone=True)),
    Index("ix_inventory_store_addresses_store", "client_id", "location_id", "id"),
    Index("ix_inventory_store_addresses_status", "status"),
)
