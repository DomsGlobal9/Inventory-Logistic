from fastapi import APIRouter
from src.ithink_app.ithink_ndr_app.controller import ithink_ndr_controller
from src.ithink_app.ithink_ndr_app.schemas import NdrRequest, NdrResponse

router = APIRouter(prefix="/ndr", tags=["iThink NDR"])


@router.post(
    "",
    response_model=NdrResponse,
    summary="Reattempt delivery or return to origin (RTO)",
    description="For shipments the courier could not deliver. A reattempt needs a date; RTO needs a remark. RTO adds return freight.",
)
async def add_ndr_actions(request: NdrRequest):
    return await ithink_ndr_controller.add_actions(request)
