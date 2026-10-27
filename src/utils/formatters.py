from typing import Optional


def format_name(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    cleaned = val.strip()
    if cleaned.isupper() and len(cleaned) <= 3:
        return cleaned
    return cleaned.title()


def clean_coordinate(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    cleaned = val.strip()
    if cleaned == "" or cleaned.upper() == "NA":
        return None
    return cleaned
