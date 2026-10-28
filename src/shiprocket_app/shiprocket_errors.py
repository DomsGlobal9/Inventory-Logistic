from typing import Any, Awaitable
from fastapi import HTTPException, status
from src.shiprocket_app.shiprocket_client import ShiprocketAPIError, ShiprocketUnavailableError
from src.shiprocket_app.shiprocket_auth_app.services import ShiprocketCredentialsError


def to_http_exception(exc: Exception) -> HTTPException:
    """Map a Shiprocket error to the HTTP error our API returns. Shared by every shiprocket_<topic>_app controller."""
    if isinstance(exc, ShiprocketCredentialsError):
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    if isinstance(exc, ShiprocketUnavailableError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    if isinstance(exc, ShiprocketAPIError):
        # 401/403 after a fresh login means our Shiprocket API user itself is rejected: a server-side problem.
        if exc.status_code in (401, 403):
            return HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Shiprocket rejected the API user: {exc.message}",
            )
        # Validation / not-found errors are caused by the caller's input: pass them through with Shiprocket's details.
        if exc.status_code in (400, 404, 422):
            detail = {"message": exc.message}
            if isinstance(exc.payload, dict) and exc.payload.get("errors"):
                detail["errors"] = exc.payload["errors"]
            return HTTPException(status_code=exc.status_code, detail=detail)
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Shiprocket error: {exc.message}")

    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Unexpected error while calling Shiprocket: {exc}",
    )


async def call_shiprocket(task: Awaitable[Any]) -> Any:
    """Await a service call and turn any Shiprocket error into the matching HTTPException (for controllers)."""
    try:
        return await task
    except HTTPException:
        raise
    except Exception as exc:
        raise to_http_exception(exc)
