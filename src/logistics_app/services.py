import asyncio
import logging
import time
from typing import Dict, List, Optional, Tuple
from src.config.logistics_config import ENABLED_PROVIDERS, QUOTE_TIMEOUT_SECONDS
from src.logistics_app.providers import PROVIDERS
from src.logistics_app.providers.base import LogisticsProvider
from src.logistics_app.schemas import BookShipmentRequest, ProviderResult, Quote, QuoteQuery


class UnknownProviderError(ValueError):
    """The request names a provider that is not enabled."""

logger = logging.getLogger(__name__)


class LogisticsService:
    def __init__(self, providers: Optional[Dict[str, LogisticsProvider]] = None, timeout: float = QUOTE_TIMEOUT_SECONDS):
        self.providers = providers if providers is not None else {c: PROVIDERS[c] for c in ENABLED_PROVIDERS if c in PROVIDERS}
        self.timeout = timeout

    async def _ask(self, provider: LogisticsProvider, query: QuoteQuery) -> Tuple[List[Quote], ProviderResult]:
        """Ask one provider, within the time limit. Never raises: failures become a status."""
        start = time.perf_counter()

        def elapsed() -> int:
            return int((time.perf_counter() - start) * 1000)

        try:
            quotes = await asyncio.wait_for(provider.quote(query), self.timeout)
            return quotes, ProviderResult(provider=provider.code, status="ok", quotes=len(quotes), duration_ms=elapsed())
        except asyncio.TimeoutError:
            logger.warning("Quote from %s timed out after %.1fs", provider.code, self.timeout)
            return [], ProviderResult(provider=provider.code, status="timeout", duration_ms=elapsed(),
                                      message=f"No answer within {int(self.timeout * 1000)} ms")
        except Exception as exc:
            logger.warning("Quote from %s failed: %s", provider.code, exc)
            message = getattr(exc, "message", None) or str(exc) or exc.__class__.__name__
            return [], ProviderResult(provider=provider.code, status="error", duration_ms=elapsed(), message=message)

    async def get_quotes(self, query: QuoteQuery) -> dict:
        # All providers at the same time: total time ≈ the slowest provider, capped by the time limit.
        results = await asyncio.gather(*(self._ask(p, query) for p in self.providers.values()))
        quotes = sorted((q for qs, _ in results for q in qs), key=lambda q: (q.rate is None, q.rate or 0))
        timed = [q for q in quotes if q.estimated_delivery_days is not None]
        return {
            "serviceable": bool(quotes),
            "pickup_postcode": query.pickup_postcode,
            "delivery_postcode": query.delivery_postcode,
            "total_quotes": len(quotes),
            "cheapest": quotes[0] if quotes and quotes[0].rate is not None else None,
            "fastest": min(timed, key=lambda q: q.estimated_delivery_days) if timed else None,
            "quotes": quotes,
            "providers": [result for _, result in results],
        }

    async def book(self, request: BookShipmentRequest) -> dict:
        # Booking goes only to the partner that owns the chosen quote (see ADR-001).
        provider = self.providers.get(request.provider)
        if provider is None:
            raise UnknownProviderError(f"Unknown provider '{request.provider}'. Enabled: {', '.join(self.providers)}")
        logger.info("Booking %s with %s courier %s", request.order_number, request.provider, request.courier_id)
        return await provider.book(request)


logistics_service = LogisticsService()
