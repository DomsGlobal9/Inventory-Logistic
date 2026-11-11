"""Tables for boutiques and their pickup addresses (created at startup, see src/core/db.py).

Every boutique ships on Scaleezy's own Shiprocket and iThink accounts, so the partners cannot
tell boutiques apart: this is the one record of which pickup belongs to which boutique, and of
what each partner calls it.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text
from src.core.db import metadata

# A boutique, by the ID the CRM gives it (never changes, unlike its name).
boutiques = Table(
    "boutiques", metadata,
    Column("boutique_id", String(64), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# One pickup address of a boutique.
#   status: PENDING_APPROVAL → (Scaleezy approves) VERIFYING → READY, or REJECTED;
#           RETIRED once the boutique removes it or a newer version of it is ready.
#   A READY pickup whose address changes is not edited: a new row with `replaces_id` waits for
#   approval, and the old one stays usable until the new one is READY.
boutique_pickups = Table(
    "boutique_pickups", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("boutique_id", String(64), ForeignKey("boutiques.boutique_id"), nullable=False),
    Column("label", String(100)),                    # the boutique's name for it ("Main store")
    Column("contact_name", String(100), nullable=False),
    Column("phone", String(10), nullable=False),
    Column("email", String(254), nullable=False),
    Column("address", String(80), nullable=False),
    Column("address_2", String(80)),
    Column("city", String(30), nullable=False),
    Column("state", String(50), nullable=False),
    Column("pincode", String(6), nullable=False),
    Column("status", String(20), nullable=False),
    Column("is_default", Boolean, nullable=False, default=False),
    Column("replaces_id", Integer),
    Column("reject_reason", Text),
    Column("problem", Text),                         # staff only: what a partner refused, to fix and retry
    Column("reviewed_by", String(200)),
    Column("reviewed_at", DateTime(timezone=True)),
    # What each partner calls it. Staff only: boutiques never see these.
    Column("shiprocket_location", String(36)),
    Column("shiprocket_phone_verified", Boolean, nullable=False, default=False),
    Column("ithink_warehouse_id", Integer),
    Column("ithink_status", String(20)),              # pending / approved, as iThink says
    Column("ithink_checked_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("ready_at", DateTime(timezone=True)),
    Column("retired_at", DateTime(timezone=True)),
    Index("ix_boutique_pickups_boutique_status", "boutique_id", "status"),
    Index("ix_boutique_pickups_status", "status"),
)
