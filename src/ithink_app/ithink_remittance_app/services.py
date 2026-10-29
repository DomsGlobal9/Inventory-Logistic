from datetime import date
from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_errors import is_no_data
from src.ithink_app.ithink_remittance_app.repository import IThinkRemittanceRepository
from src.shiprocket_app.shiprocket_parsers import to_float, to_str

_AMOUNTS = (
    "cod_generated", "bill_adjusted", "refund_adjusted", "transaction_charges", "transaction_gst_charges",
    "wallet_amount", "advance_hold", "cod_remitted",
)


def _rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    data = payload.get("data")
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


class IThinkRemittanceService:
    def __init__(self, repository: Optional[IThinkRemittanceRepository] = None):
        self.repository = repository or IThinkRemittanceRepository()

    async def list_remittances(self, day: date) -> Dict[str, Any]:
        try:
            rows = _rows(await self.repository.get_remittance(day))
        except Exception as exc:
            if is_no_data(exc):
                return {"date": day, "total": 0, "remittances": [], "message": exc.message}
            raise
        remittances = [
            {"remittance_id": to_str(r.get("remittance_id")), "remittance_date": to_str(r.get("remittance_date")), **{k: to_float(r.get(k)) for k in _AMOUNTS}}
            for r in rows
        ]
        return {"date": day, "total": len(remittances), "remittances": remittances, "message": None}

    async def remittance_details(self, day: date) -> Dict[str, Any]:
        try:
            rows = _rows(await self.repository.get_remittance_details(day))
        except Exception as exc:
            if is_no_data(exc):
                return {"date": day, "total": 0, "total_amount": 0.0, "shipments": [], "message": exc.message}
            raise
        shipments = [
            {
                "awb": to_str(r.get("airway_bill_no")),
                "order_no": to_str(r.get("order_no")),
                "amount": to_float(r.get("price")),
                "delivered_date": to_str(r.get("delivered_date")),
            }
            for r in rows
        ]
        total_amount = round(sum(s["amount"] or 0 for s in shipments), 2)
        return {"date": day, "total": len(shipments), "total_amount": total_amount, "shipments": shipments, "message": None}


ithink_remittance_service = IThinkRemittanceService()
