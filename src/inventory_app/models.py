"""Tables for the ScaleEzy Inventory integration (created at startup, see src/core/db.py)."""
from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Table, Text, UniqueConstraint,
)
from src.core.db import metadata

# A shop (Inventory's clientId) that uses Logistics.
shops = Table(
    "inventory_shops", metadata,
    Column("client_id", String(100), primary_key=True),
    Column("name", String(200)),
    Column("enabled", Boolean, nullable=False, default=False),
    Column("enabled_at", DateTime(timezone=True)),
    Column("disabled_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

# Which partner pickup address each of the shop's stores ships from. Set up once per store.
pickups = Table(
    "inventory_pickups", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("client_id", String(100), ForeignKey("inventory_shops.client_id"), nullable=False),
    Column("location_id", String(100), nullable=False),  # Inventory's pickup.location_id
    Column("name", String(200)),                          # Inventory's store name, for people
    Column("postcode", String(6), nullable=False),         # the store's PIN, for quotes
    Column("shiprocket_location", String(100)),            # Shiprocket pickup location name
    Column("ithink_warehouse_id", Integer),                # iThink warehouse ID
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("client_id", "location_id", name="uq_inventory_pickup_store"),
)

# Every event Inventory sent us, stored once by its id (a repeat is ignored).
events = Table(
    "inventory_events", metadata,
    Column("id", String(100), primary_key=True),
    Column("client_id", String(100), nullable=False),
    Column("sequence", String(40)),
    Column("kind", String(60), nullable=False),
    Column("occurred_at", String(40)),
    Column("payload", JSON, nullable=False),
    Column("delivery_id", String(100)),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Index("ix_inventory_events_client_seq", "client_id", "sequence"),
)

# A packed parcel and how far we have taken it.
#   state: READY (waiting to be booked) → BOOKING → BOOKED, or one of the waits in services.py (see `problem`).
#   status: the last status we reported to Inventory (BOOKED, IN_TRANSIT, DELIVERED, ...).
parcels = Table(
    "inventory_parcels", metadata,
    Column("parcel_id", String(100), primary_key=True),
    Column("client_id", String(100), nullable=False),
    Column("event_id", String(100)),
    Column("order_number", String(60)),
    Column("dispatch_number", String(60)),
    Column("payload", JSON, nullable=False),
    Column("state", String(20), nullable=False),
    Column("problem", Text),
    Column("provider", String(30)),
    Column("courier_id", String(60)),
    Column("courier_name", String(120)),
    Column("awb", String(60)),
    Column("provider_order_id", String(60)),
    Column("shipment_id", String(60)),
    Column("tracking_url", Text),
    Column("label_url", Text),
    Column("rate", Float),
    Column("status", String(30)),
    Column("status_at", DateTime(timezone=True)),
    Column("booked_at", DateTime(timezone=True)),
    Column("tracked_at", DateTime(timezone=True)),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Index("ix_inventory_parcels_client_state", "client_id", "state"),
)

# The outbox: every update we owe Inventory, sent in order per parcel and retried until accepted.
#   state: PENDING → SENT, or FAILED (refused, or out of attempts: a person has to look).
updates = Table(
    "inventory_updates", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("parcel_id", String(100), ForeignKey("inventory_parcels.parcel_id"), nullable=False),
    Column("client_id", String(100), nullable=False),
    Column("body", JSON, nullable=False),
    Column("state", String(10), nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("last_error", Text),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("sent_at", DateTime(timezone=True)),
    Index("ix_inventory_updates_due", "state", "next_attempt_at"),
)
