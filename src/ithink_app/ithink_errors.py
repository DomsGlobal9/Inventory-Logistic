import re
from typing import Any, Awaitable, List
from fastapi import HTTPException, status
from src.ithink_app.ithink_client import IThinkAPIError, IThinkCredentialsError, IThinkUnavailableError
from src.ithink_app.ithink_schemas import AWB_PATTERN, split_list

# iThink answers "nothing matched" as an error ("No data found.", "No orders found.", "No Remittance Found for This Date.").
_NO_DATA = re.compile(r"\bno\b.*\bfound\b|\bno data\b", re.IGNORECASE)


def is_no_data(exc: Exception) -> bool:
    return isinstance(exc, IThinkAPIError) and bool(_NO_DATA.search(exc.message))


def awbs_from_query(text: str, limit: int) -> List[str]:
    """Comma-separated AWB query value -> list, or 422 when empty, invalid or over `limit`."""
    awbs = split_list(text)
    bad = [a for a in awbs if not re.match(AWB_PATTERN, a)]
    if not awbs or bad or len(awbs) > limit:
        detail = f"Invalid AWB number(s): {', '.join(bad)}" if bad else f"Give 1 to {limit} AWB numbers"
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)
    return awbs


def to_http_exception(exc: Exception) -> HTTPException:
    """Map an iThink error to the HTTP error our API returns. Shared by every ithink_<topic>_app controller."""
    if isinstance(exc, IThinkCredentialsError):
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    if isinstance(exc, IThinkUnavailableError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    if isinstance(exc, IThinkAPIError):
        if exc.status_code in (401, 403) or "access token" in exc.message.lower() or "secret key" in exc.message.lower():
            return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"iThink rejected the API credentials: {exc.message}")
        # Everything else is about the caller's input (invalid AWB, bad date range, unknown warehouse …).
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"message": exc.message})

    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Unexpected error while calling iThink Logistics: {exc}",
    )


async def call_ithink(task: Awaitable[Any]) -> Any:
    """Await a service call and turn any iThink error into the matching HTTPException (for controllers)."""
    try:
        return await task
    except HTTPException:
        raise
    except Exception as exc:
        raise to_http_exception(exc)
