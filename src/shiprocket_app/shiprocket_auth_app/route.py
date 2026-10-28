from fastapi import APIRouter
from src.shiprocket_app.shiprocket_auth_app.controller import shiprocket_auth_controller
from src.shiprocket_app.shiprocket_auth_app.schemas import ShiprocketAuthStatusResponse, ShiprocketLogoutResponse

router = APIRouter(
    prefix="/auth",
    tags=["Shiprocket Auth"],
)


@router.post(
    "/login",
    response_model=ShiprocketAuthStatusResponse,
    summary="Log in to Shiprocket",
    description="Logs in with USEREMAIL / USERPASSWORD from .env and caches the token (valid 10 days). The token itself is never returned.",
)
async def login():
    return await shiprocket_auth_controller.login()


@router.get(
    "/status",
    response_model=ShiprocketAuthStatusResponse,
    summary="Shiprocket session status",
    description="Shows whether a Shiprocket token is cached and when it expires. Does not call Shiprocket.",
)
async def get_status():
    return shiprocket_auth_controller.status()


@router.post(
    "/logout",
    response_model=ShiprocketLogoutResponse,
    summary="Log out from Shiprocket",
    description="Invalidates the cached Shiprocket token.",
)
async def logout():
    return await shiprocket_auth_controller.logout()
