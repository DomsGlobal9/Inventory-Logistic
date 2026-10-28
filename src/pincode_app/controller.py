import re
from fastapi import HTTPException, status
from app.modules.postal_code.service import postal_code_service, PostalCodeService
from app.modules.postal_code.schemas import PostalCodeResponse


class PostalCodeController:
    def __init__(self, service: PostalCodeService = postal_code_service):
        self.service = service

    async def get_pincode_details(self, pincode: str, source: str = "internal") -> PostalCodeResponse:
        cleaned_code = pincode.strip() if pincode else ""

        if not cleaned_code or not re.match(r"^\d{6}$", cleaned_code):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid postal code format '{pincode}'. Expected a 6-digit numeric PIN code.",
            )

        normalized_source = source.strip().lower() if source else "internal"
        if normalized_source not in ("internal", "external"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid source '{source}'. Expected 'internal' or 'external'.",
            )

        try:
            result = await self.service.get_pincode_details(cleaned_code, source=normalized_source)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"An unexpected error occurred while fetching postal code details: {str(exc)}",
            )

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Postal code '{cleaned_code}' not found via {normalized_source} source.",
            )

        return PostalCodeResponse(**result)


postal_code_controller = PostalCodeController()
