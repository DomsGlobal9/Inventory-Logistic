from datetime import date
from typing import List, Optional
from pydantic import BaseModel, Field


class Remittance(BaseModel):
    remittance_id: Optional[str] = None
    remittance_date: Optional[str] = None
    cod_generated: Optional[float] = Field(None, description="COD collected from customers")
    bill_adjusted: Optional[float] = Field(None, description="Freight bills deducted")
    refund_adjusted: Optional[float] = None
    transaction_charges: Optional[float] = None
    transaction_gst_charges: Optional[float] = None
    wallet_amount: Optional[float] = Field(None, description="Moved to the iThink wallet")
    advance_hold: Optional[float] = None
    cod_remitted: Optional[float] = Field(None, description="Paid out to the bank account")


class RemittanceListResponse(BaseModel):
    date: date
    total: int
    remittances: List[Remittance]
    message: Optional[str] = None


class RemittanceShipment(BaseModel):
    awb: Optional[str] = None
    order_no: Optional[str] = None
    amount: Optional[float] = None
    delivered_date: Optional[str] = None


class RemittanceDetailsResponse(BaseModel):
    date: date
    total: int
    total_amount: float = Field(..., description="Sum of the shipments' COD amounts")
    shipments: List[RemittanceShipment]
    message: Optional[str] = None
