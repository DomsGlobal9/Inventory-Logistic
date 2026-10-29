from typing import Annotated
from fastapi import APIRouter, Query
from src.ithink_app.ithink_errors import awbs_from_query
from src.ithink_app.ithink_shipping_app.controller import ithink_shipping_controller
from src.ithink_app.ithink_shipping_app.schemas import DocumentResponse, LabelOptions

# PDFs for booked shipments: /ithink/shipping/label, /manifest, /invoice
router = APIRouter(prefix="/shipping", tags=["iThink Shipping Documents"])

MAX_AWBS = 100
AwbQuery = Annotated[str, Query(min_length=6, description=f"Comma-separated AWB numbers (max {MAX_AWBS})")]


@router.get("/label", response_model=DocumentResponse, summary="Shipping label PDF")
async def get_label(awb_numbers: AwbQuery, options: Annotated[LabelOptions, Query()]):
    return await ithink_shipping_controller.get_document("label", awbs_from_query(awb_numbers, MAX_AWBS), options)


@router.get("/manifest", response_model=DocumentResponse, summary="Manifest PDF (handed to the courier at pickup)")
async def get_manifest(awb_numbers: AwbQuery):
    return await ithink_shipping_controller.get_document("manifest", awbs_from_query(awb_numbers, MAX_AWBS))


@router.get("/invoice", response_model=DocumentResponse, summary="Invoice PDF")
async def get_invoice(awb_numbers: AwbQuery):
    return await ithink_shipping_controller.get_document("invoice", awbs_from_query(awb_numbers, MAX_AWBS))
