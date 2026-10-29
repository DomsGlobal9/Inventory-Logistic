from typing import Any, Dict, List, Optional
from src.ithink_app.ithink_client import IThinkUnavailableError
from src.ithink_app.ithink_schemas import join_awbs
from src.ithink_app.ithink_shipping_app.repository import IThinkShippingRepository
from src.ithink_app.ithink_shipping_app.schemas import DocumentType, LabelOptions
from src.shiprocket_app.shiprocket_parsers import to_str


def _flag(value: Optional[bool]) -> str:
    return "" if value is None else ("1" if value else "0")


class IThinkShippingService:
    def __init__(self, repository: Optional[IThinkShippingRepository] = None):
        self.repository = repository or IThinkShippingRepository()

    async def get_document(self, document: DocumentType, awb_numbers: List[str], options: Optional[LabelOptions] = None) -> Dict[str, Any]:
        data: Dict[str, Any] = {"awb_numbers": join_awbs(awb_numbers)}
        if document == "label" and options:
            data.update({
                "page_size": options.page_size,
                "display_cod_prepaid": _flag(options.show_cod_prepaid),
                "display_shipper_mobile": _flag(options.show_shipper_mobile),
                "display_shipper_address": _flag(options.show_shipper_address),
            })
        payload = await self.repository.get_document(document, data)
        url = to_str(payload.get("file_name"))
        if not url:
            raise IThinkUnavailableError(f"iThink returned no {document} file")
        return {"document": document, "awb_count": len(awb_numbers), "file_url": url}


ithink_shipping_service = IThinkShippingService()
