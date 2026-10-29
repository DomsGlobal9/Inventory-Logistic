from fastapi import HTTPException, status
from src.logistics_app.services import LogisticsService, UnknownProviderError, logistics_service
from src.logistics_app.schemas import BookShipmentRequest, BookShipmentResponse, QuoteQuery, QuoteResponse


class LogisticsController:
    def __init__(self, service: LogisticsService = logistics_service):
        self.service = service

    async def get_quotes(self, query: QuoteQuery) -> QuoteResponse:
        # Provider failures are reported inside the response, so this never fails because of one provider.
        return QuoteResponse(**await self.service.get_quotes(query))

    async def book(self, request: BookShipmentRequest) -> BookShipmentResponse:
        # Provider errors arrive here already mapped to HTTPException by each connector.
        try:
            return BookShipmentResponse(**await self.service.book(request))
        except UnknownProviderError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


logistics_controller = LogisticsController()
