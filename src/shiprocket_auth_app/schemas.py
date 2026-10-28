from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class ShiprocketAuthStatusResponse(BaseModel):
    authenticated: bool = Field(..., description="Whether a usable Shiprocket token is cached")
    email: Optional[str] = Field(None, description="Shiprocket API user email")
    company_id: Optional[str] = Field(None, description="Shiprocket company ID")
    issued_at: Optional[datetime] = Field(None, description="When the token was issued (UTC)")
    expires_at: Optional[datetime] = Field(None, description="When Shiprocket expires the token (UTC, 10 days)")
    refresh_after: Optional[datetime] = Field(None, description="When the service will log in again automatically (UTC)")
    message: str = Field(..., description="Informational message")


class ShiprocketLogoutResponse(BaseModel):
    logged_out: bool = Field(..., description="Whether an active session was logged out")
    message: str = Field(..., description="Informational message")
