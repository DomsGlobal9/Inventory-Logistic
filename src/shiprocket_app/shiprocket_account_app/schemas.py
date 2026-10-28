from datetime import date
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from src.shiprocket_app.shiprocket_schemas import PageQuery, Pagination


class WalletBalanceResponse(BaseModel):
    balance: float = Field(..., description="Wallet balance in ₹ (negative when Shiprocket is owed money)")
    currency: str = "INR"


class StatementQuery(PageQuery):
    from_date: Optional[date] = Field(None, description="YYYY-MM-DD")
    to_date: Optional[date] = Field(None, description="YYYY-MM-DD")


class StatementEntry(BaseModel):
    transaction_id: Optional[str] = None
    order_id: Optional[str] = None
    channel_order_id: Optional[str] = None
    awb_code: Optional[str] = None
    description: Optional[str] = None
    action: Optional[str] = None
    debit_amount: Optional[float] = None
    credit_amount: Optional[float] = None
    balance_amount: Optional[float] = None
    charged_weight: Optional[str] = None
    created_at: Optional[str] = None


class StatementResponse(BaseModel):
    entries: List[StatementEntry]
    pagination: Pagination


class DiscrepancyResponse(BaseModel):
    total: int
    discrepancies: List[Dict[str, Any]] = Field(..., description="Shipments where the courier's weight differs from the declared weight")
    message: Optional[str] = None
