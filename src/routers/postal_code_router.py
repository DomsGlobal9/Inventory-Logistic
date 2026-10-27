from fastapi import APIRouter, Path, Query
from src.controllers.postal_code_controller import postal_code_controller
from src.schemas.postal_code import PostalCodeResponse

router = APIRouter(
    prefix="/api/v1/postal-code",
    tags=["Postal Code"],
)


@router.get(
    "/{pincode}",
    response_model=PostalCodeResponse,
    summary="Get postal PIN code details",
    description="Retrieve postal PIN code details. Use query param `source=internal` for fast local dataset lookup (default) or `source=external` for live India Post API with branch details.",
)
async def get_postal_code(
    pincode: str = Path(
        ...,
        description="6-digit Indian postal PIN code (e.g. 752002, 560001, 110001)",
        examples=["752002"],
    ),
    source: str = Query(
        "internal",
        description="Data source: 'internal' (local dataset) or 'external' (India Post API)",
        examples=["internal", "external"],
    ),
):
    return await postal_code_controller.get_pincode_details(pincode, source=source)
