"""Reading a partner's refusal."""
import re
from typing import Optional
from src.config.wallet_config import NO_BALANCE_WORDS

_NO_BALANCE = re.compile(NO_BALANCE_WORDS, re.IGNORECASE)


def refused_for_balance(message: Optional[str]) -> bool:
    """Did the partner refuse because OUR account has no money? That is never the shop's problem."""
    return bool(_NO_BALANCE.search(message or ""))
