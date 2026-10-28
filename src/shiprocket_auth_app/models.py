from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from src.config.shiprocket_config import (
    SHIPROCKET_TOKEN_TTL_HOURS,
    SHIPROCKET_TOKEN_REFRESH_MARGIN_HOURS,
)


@dataclass
class ShiprocketToken:
    """In-memory Shiprocket session (the token itself is never returned by our API)."""

    token: str
    email: Optional[str]
    company_id: Optional[str]
    issued_at: datetime

    @property
    def expires_at(self) -> datetime:
        return self.issued_at + timedelta(hours=SHIPROCKET_TOKEN_TTL_HOURS)

    @property
    def refresh_after(self) -> datetime:
        return self.expires_at - timedelta(hours=SHIPROCKET_TOKEN_REFRESH_MARGIN_HOURS)

    def is_usable(self) -> bool:
        return datetime.now(timezone.utc) < self.refresh_after
