"""Whole paise, always. Partners speak in rupees with decimals; that is turned into paise here, once."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def to_paise(rupees: Any) -> int:
    """62.35 -> 6235. Through text, so 1.005 is never 1.00499999."""
    return int((Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def percent_of(paise: int, percent: Any) -> int:
    return int((Decimal(paise) * Decimal(str(percent)) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupees(paise: int, always_paise: bool = False) -> str:
    """For people: ₹60, ₹59.50, -₹1, ₹1,20,000. `always_paise`: ₹60.00, where amounts stand side by side."""
    whole, part = divmod(abs(paise), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    text = ",".join([*groups, tail])
    return f"{'-' if paise < 0 else ''}₹{text}" + (f".{part:02d}" if part or always_paise else "")
