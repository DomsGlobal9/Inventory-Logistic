from fastapi import HTTPException, status
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_auth_app.services import (
    ShiprocketAuthService,
    ShiprocketCredentialsError,
    shiprocket_auth_service,
)
from src.shiprocket_app.shiprocket_auth_app.schemas import ShiprocketAuthStatusResponse, ShiprocketLogoutResponse


class ShiprocketAuthController:
    def __init__(self, service: ShiprocketAuthService = shiprocket_auth_service):
        self.service = service

    async def login(self) -> ShiprocketAuthStatusResponse:
        try:
            result = await self.service.login()
        except ShiprocketCredentialsError as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
        except ShiprocketAPIError as exc:
            if exc.status_code in (400, 401, 403):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Shiprocket login failed: {exc.message}",
                )
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Shiprocket error: {exc.message}")
        except ShiprocketUnavailableError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        return ShiprocketAuthStatusResponse(**result)
    

    def status(self) -> ShiprocketAuthStatusResponse:
        return ShiprocketAuthStatusResponse(**self.service.status())
    

    async def logout(self) -> ShiprocketLogoutResponse:
        try:
            result = await self.service.logout()
        except ShiprocketAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Shiprocket error: {exc.message}")
        except ShiprocketUnavailableError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

        return ShiprocketLogoutResponse(**result)


shiprocket_auth_controller = ShiprocketAuthController()
