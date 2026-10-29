from typing import Any, Dict, Optional
from src.ithink_app.ithink_ndr_app.repository import IThinkNdrRepository
from src.ithink_app.ithink_ndr_app.schemas import NdrAction, NdrRequest
from src.ithink_app.ithink_schemas import parse_results

ACTIONS = {"reattempt": "1", "rto": "2"}
ADDRESS_TYPES = {"home": "1", "office": "2"}


def build_ndr_shipment(item: NdrAction) -> Dict[str, Any]:
    return {
        "awb_numbers": item.awb_number,
        "ndr_action": ACTIONS[item.action],
        "reattempt_date": item.reattempt_date.isoformat() if item.reattempt_date else "",
        "reattempt_time": item.reattempt_time.strftime("%H:%M:%S") if item.reattempt_time else "",
        "reattempt_mobile_number": item.mobile or "",
        "reattempt_address": item.address or "",
        "reattempt_address_type": ADDRESS_TYPES.get(item.address_type or "", ""),
        "rto_remark": item.rto_remark or "",
    }


class IThinkNdrService:
    def __init__(self, repository: Optional[IThinkNdrRepository] = None):
        self.repository = repository or IThinkNdrRepository()

    async def add_actions(self, request: NdrRequest) -> Dict[str, Any]:
        payload = await self.repository.add_action([build_ndr_shipment(s) for s in request.shipments])
        results = parse_results(payload.get("data"))  # keyed by AWB
        ok = sum(r["success"] for r in results)
        return {
            "success": ok == len(request.shipments),
            "message": f"{ok} of {len(request.shipments)} NDR action(s) accepted",
            "results": results,
        }


ithink_ndr_service = IThinkNdrService()
