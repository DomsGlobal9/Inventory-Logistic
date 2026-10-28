from typing import Any, Dict, Optional
from src.shiprocket_app.shiprocket_client import ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_parsers import to_float, to_str
from src.shiprocket_app.shiprocket_schemas import data_list, data_object, parse_pagination
from src.shiprocket_app.shiprocket_account_app.repository import ShiprocketAccountRepository
from src.shiprocket_app.shiprocket_account_app.schemas import StatementQuery


def _format_entry(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "transaction_id": to_str(raw.get("transaction_id")),
        "order_id": to_str(raw.get("order_id")),
        "channel_order_id": to_str(raw.get("channel_order_id")),
        "awb_code": to_str(raw.get("awb_code")),
        "description": to_str(raw.get("description")),
        "action": to_str(raw.get("action")),
        "debit_amount": to_float(raw.get("debit_amount")),
        "credit_amount": to_float(raw.get("credit_amount")),
        "balance_amount": to_float(raw.get("balance_amount")),
        "charged_weight": to_str(raw.get("charged_weight")),
        "created_at": to_str(raw.get("created_at")),
    }


class ShiprocketAccountService:
    def __init__(self, repository: Optional[ShiprocketAccountRepository] = None):
        self.repository = repository or ShiprocketAccountRepository()

    async def get_wallet_balance(self) -> Dict[str, Any]:
        data = data_object(await self.repository.get_wallet_balance())
        balance = to_float((data or {}).get("balance_amount"))
        if balance is None:
            raise ShiprocketUnavailableError("Unexpected wallet balance response from Shiprocket")
        return {"balance": balance, "currency": "INR"}

    async def get_statement(self, query: StatementQuery) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page": query.page, "per_page": query.per_page}
        if query.from_date:
            params["from"] = query.from_date.isoformat()
        if query.to_date:
            params["to"] = query.to_date.isoformat()
        payload = await self.repository.get_statement(params)
        entries = [_format_entry(e) for e in data_list(payload)]
        meta = payload.get("meta") if isinstance(payload, dict) else None
        return {"entries": entries, "pagination": parse_pagination(meta, query.page, query.per_page, len(entries))}

    async def get_discrepancies(self) -> Dict[str, Any]:
        payload = await self.repository.get_discrepancies()
        items = data_list(payload)
        message = to_str(payload.get("upper_fold_text")) if isinstance(payload, dict) and items else None
        return {"total": len(items), "discrepancies": items, "message": message or ("No weight discrepancies" if not items else None)}


shiprocket_account_service = ShiprocketAccountService()
