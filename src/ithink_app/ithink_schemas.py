import re
from datetime import date
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator
from src.shiprocket_app.shiprocket_parsers import to_float, to_int, to_str

# Shared by the ithink_<topic>_app schemas.

AWB_PATTERN = r"^[A-Za-z0-9]{6,30}$"
_SPLIT = re.compile(r"[\s,]+")


def split_list(text: Optional[str]) -> List[str]:
    """"a, b  c" -> ["a", "b", "c"] (no duplicates, order kept)."""
    return list(dict.fromkeys(part for part in _SPLIT.split(text or "") if part))


def join_awbs(awbs: List[str]) -> str:
    return ",".join(awbs)


class DateRange(BaseModel):
    start_date: date = Field(..., description="From date (YYYY-MM-DD)")
    end_date: date = Field(..., description="To date (YYYY-MM-DD)")

    @model_validator(mode="after")
    def _check_range(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class MessageResponse(BaseModel):
    success: bool = True
    message: str


class AwbResult(BaseModel):
    """Per-AWB / per-order outcome of a bulk action (cancel, NDR, create)."""

    key: str = Field(..., description="AWB number or the position iThink gave the row")
    success: bool
    remark: Optional[str] = None
    reference: Optional[str] = Field(None, description="Order number iThink echoes back (refnum)")


class Product(BaseModel):
    name: Optional[str] = None
    sku: Optional[str] = None
    quantity: Optional[int] = None
    price: Optional[float] = None
    discount: Optional[float] = None
    tax_rate: Optional[float] = None
    hsn_code: Optional[str] = None


def parse_products(rows: Any) -> List[Dict[str, Any]]:
    return [
        {
            "name": to_str(p.get("product_name")),
            "sku": to_str(p.get("product_sku")),
            "quantity": to_int(p.get("product_quantity")),
            "price": to_float(p.get("product_price")),
            "discount": to_float(p.get("product_discount")),
            "tax_rate": to_float(p.get("product_tax_rate")),
            "hsn_code": to_str(p.get("product_hsn_code")),
        }
        for p in rows or []
        if isinstance(p, dict)
    ]


def join_address(*parts: Any) -> Optional[str]:
    text = ", ".join(str(p).strip().strip(",") for p in parts if p and str(p).strip())
    return text or None


def parse_results(data: Any) -> List[Dict[str, Any]]:
    """iThink's {"1": {"status": "Success", "remark": "", "refnum": "GK0034"}, …} as a list."""
    if not isinstance(data, dict):
        return []
    rows = []
    for key, row in data.items():
        if not isinstance(row, dict):
            continue
        rows.append({
            "key": str(key),
            "success": str(row.get("status", "")).lower() == "success",
            "remark": (str(row.get("remark")).strip() or None) if row.get("remark") is not None else None,
            "reference": row.get("refnum") or None,
        })
    return rows
