from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from src.shiprocket_app.shiprocket_parsers import to_int


class PageQuery(BaseModel):
    """Common paging query for Shiprocket list endpoints."""

    page: int = Field(1, ge=1)
    per_page: int = Field(20, ge=1, le=100)


class Pagination(BaseModel):
    total: int = 0
    count: int = 0
    per_page: int = 0
    current_page: int = 1
    total_pages: int = 1
    has_next: bool = False
    total_known: bool = Field(True, description="False when Shiprocket gives no real total (only a 'next page' link)")


def parse_pagination(meta: Any, page: int, per_page: int, count: int) -> Dict[str, Any]:
    """Shiprocket's meta.pagination, with gaps filled.

    Some endpoints (e.g. shipments) send `total` as text equal to the page size and `total_pages` as null;
    only `links.next` tells whether another page exists.
    """
    raw = (meta or {}).get("pagination") if isinstance(meta, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    links = raw.get("links") if isinstance(raw.get("links"), dict) else {}
    size = to_int(raw.get("per_page")) or per_page
    current = to_int(raw.get("current_page")) or page
    total = to_int(raw.get("total"))
    total = total if total is not None else count
    total_pages = to_int(raw.get("total_pages"))
    has_next = bool(links.get("next")) or (total_pages is not None and current < total_pages)
    total_known = total_pages is not None
    if total_pages is None:
        total_pages = current + 1 if has_next else current
    return {
        "total": total,
        "count": to_int(raw.get("count")) or count,
        "per_page": size,
        "current_page": current,
        "total_pages": max(total_pages, 1),
        "has_next": has_next,
        "total_known": total_known,
    }


def data_list(payload: Any) -> List[Dict[str, Any]]:
    """payload['data'] as a list of dicts (empty when missing)."""
    data = payload.get("data") if isinstance(payload, dict) else None
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def data_object(payload: Any) -> Optional[Dict[str, Any]]:
    """payload['data'] as a dict, or None when Shiprocket returned nothing / an empty object."""
    data = payload.get("data") if isinstance(payload, dict) else None
    return data if isinstance(data, dict) and data else None
