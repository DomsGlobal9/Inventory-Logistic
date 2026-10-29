from typing import List, Optional
from src.ithink_app.ithink_errors import call_ithink
from src.ithink_app.ithink_shipping_app.schemas import DocumentResponse, DocumentType, LabelOptions
from src.ithink_app.ithink_shipping_app.services import IThinkShippingService, ithink_shipping_service


class IThinkShippingController:
    def __init__(self, service: IThinkShippingService = ithink_shipping_service):
        self.service = service

    async def get_document(self, document: DocumentType, awb_numbers: List[str], options: Optional[LabelOptions] = None) -> DocumentResponse:
        return DocumentResponse(**await call_ithink(self.service.get_document(document, awb_numbers, options)))


ithink_shipping_controller = IThinkShippingController()
