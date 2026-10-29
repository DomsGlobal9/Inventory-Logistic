from datetime import date, time
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from src.ithink_app.ithink_schemas import AWB_PATTERN, AwbResult


class NdrAction(BaseModel):
    """What to do with a shipment the courier could not deliver."""

    awb_number: str = Field(..., pattern=AWB_PATTERN, examples=["SDD1001008"])
    action: Literal["reattempt", "rto"] = Field(..., description="reattempt = try delivering again; rto = return to the boutique")
    reattempt_date: Optional[date] = Field(None, description="Required for reattempt")
    reattempt_time: Optional[time] = None
    mobile: Optional[str] = Field(None, pattern=r"^\d{10}$", description="Customer's number for the new attempt")
    address: Optional[str] = Field(None, description="Corrected delivery address")
    address_type: Optional[Literal["home", "office"]] = None
    rto_remark: Optional[str] = Field(None, description="Required for rto: why the parcel goes back")

    @model_validator(mode="after")
    def _required_per_action(self):
        if self.action == "reattempt" and not self.reattempt_date:
            raise ValueError("reattempt_date is required for a reattempt")
        if self.action == "rto" and not (self.rto_remark or "").strip():
            raise ValueError("rto_remark is required for RTO")
        return self


class NdrRequest(BaseModel):
    shipments: List[NdrAction] = Field(..., min_length=1, max_length=50)


class NdrResponse(BaseModel):
    success: bool
    message: str
    results: List[AwbResult]
