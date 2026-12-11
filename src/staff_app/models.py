"""The people who may open the Logistics admin page, and their sign-ins."""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text
from src.core.db import metadata

When = lambda: DateTime(timezone=True)  # noqa: E731

# role: owner (wallet money and people) / staff (daily work: sees wallets, cannot change them)
# seed_hash: only on the account made from STAFF_FIRST_EMAIL: the password it was made with. A new
#            STAFF_FIRST_PASSWORD on the server does not match it any more, and so resets that account.
staff_users = Table(
    "staff_users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", String(200), nullable=False, unique=True),  # lower case
    Column("name", String(100), nullable=False),
    Column("role", String(10), nullable=False),
    Column("active", Boolean, nullable=False),
    Column("password_hash", Text, nullable=False),              # scrypt: cannot be read back
    Column("must_change_password", Boolean, nullable=False),    # true after we made the password for them
    Column("seed_hash", Text),
    Column("created_by", String(200)),
    Column("created_at", When(), nullable=False),
    Column("updated_at", When(), nullable=False),
    Column("last_sign_in_at", When()),
)

# A sign-in. The browser holds the token; we keep only its hash, so this table opens nothing.
staff_sessions = Table(
    "staff_sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", Integer, ForeignKey("staff_users.id"), nullable=False),
    Column("created_at", When(), nullable=False),
    Column("expires_at", When(), nullable=False),
    Index("ix_staff_sessions_user", "user_id"),
)
