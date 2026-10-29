# ADR-001: Multi-provider logistics layer with cached, parallel rate comparison

**Status:** Proposed
**Date:** 2026-10-29
**Deciders:** Backend lead, Scaleezy product owner
**Scope:** `Scaleezy-Logistic` backend (FastAPI) and its frontend

---

## Context

### Where we are

- The backend talks to **one** logistics provider, Shiprocket, through `src/shiprocket_app/` (26 Shiprocket APIs behind 28 endpoints: auth, pickup locations, serviceability, orders, returns, shipments, products/inventory, account, countries).
- Each Shiprocket call goes through one shared async `httpx` client (`shiprocket_client.py`, keep-alive, up to 50 connections) and a cached login token (10-day validity, auto re-login on 401).
- The frontend calls Shiprocket-specific endpoints (`/api/v1/shiprocket/...`).

### What the product needs

From the Scaleezy product brief:

> Free-start logistics APIs such as iThink Logistics and Shiprocket, with pincode serviceability, shipping rate comparison, shipment booking, real-time tracking, returns and cancellations.
> Priority: zero subscription fees, minimal integration costs, and a simple multi-carrier experience for Scaleezy merchants.

So we will have **two providers soon (Shiprocket, iThink Logistics) and possibly more later**, and merchants should see **one** experience, not one screen per provider.

### The concern this ADR answers

> "If we add iThink, and later more providers, won't the website get slower?"

Shiprocket itself compares 8–10 couriers and answers in about 200–300 ms. We want comparable speed **while adding providers**.

### Measured facts (2026-10-29, from our backend to live Shiprocket)

| Call | Time |
|---|---|
| Login (once; token cached 10 days) | 874 ms |
| Serviceability, route asked recently (`500001 → 560038`) | **37 ms** |
| Serviceability, other routes, one after another | 199–298 ms each (median **202 ms**) |
| The same 5 routes **in parallel** | **112 ms total** (vs 942 ms one after another) |

What this tells us:

1. Shiprocket does **not** call its 8–10 couriers live per request. It keeps their serviceable PIN lists and rate cards in its own database and caches recent answers (the 37 ms repeat). A rate request is a lookup plus a calculation.
2. Calling several routes or providers **in parallel** costs about as much as the slowest single call.

### Forces and constraints

- **No subscription cost.** Shiprocket and iThink charge per shipment from a prepaid wallet; we must not add paid middleware. Any new infrastructure (for example Redis) must have a free tier or be optional.
- **We cannot build our own rate engine.** Aggregators do not give us couriers' raw rate cards, and their prices are account-specific (merchant discounts, fuel surcharge). Their APIs are the source of truth.
- **Providers have rate limits** and occasional slowness or outages. One provider must never block or break the merchant's screen.
- **Final price is confirmed at booking** (AWB generation, the paid step), so a slightly stale *quote* is acceptable; a stale *booking* is not.
- **Team:** small, Python/FastAPI, already familiar with the `shiprocket_app` pattern (route → controller → services → repository).

### Requirements for this decision

| Requirement | Target |
|---|---|
| Rate comparison, cached route | p95 **< 50 ms** |
| Rate comparison, uncached route | p50 **≈ 300 ms**, p95 **≤ 900 ms** (capped by per-provider time limit) |
| Effect of adding a provider | Uncached latency stays ≈ slowest provider; cached latency unchanged |
| One provider down or slow | Others still returned within the time limit; the screen shows "provider unavailable" |
| Booking / tracking / cancel / return | Talks only to the provider that owns the shipment |
| Tracking page | Reads our database (filled by webhooks), not providers, so it's < 100 ms |

---

## Decision

Build a **provider-neutral `logistics_app`** in the backend, with each provider as a **plug-in adapter** behind one interface. Rate comparison uses **cache first, then parallel fan-out with a per-provider time limit**. Every other operation goes to the **one provider that owns the shipment**. Tracking comes from **provider webhooks stored in our database**.

### 1. Structure

```text
src/
├── config/
│   └── logistics_config.py          # cache TTLs, timeouts, enabled providers, weight slab size
├── logistics_app/                    # the ONLY API the frontend uses for shipping
│   ├── route.py                      # /api/v1/logistics/...
│   ├── controller.py
│   ├── services.py                   # aggregator: fan-out, merge, sort, cache, routing to owner provider
│   ├── cache.py                      # RateCache interface: in-memory now, Redis later
│   ├── repository.py                 # our DB: shipments, tracking events
│   ├── schemas.py                    # provider-neutral models (Quote, Shipment, TrackingEvent...)
│   └── providers/
│       ├── base.py                   # LogisticsProvider protocol
│       ├── shiprocket_provider.py    # adapter over the existing src/shiprocket_app services
│       └── ithink_provider.py        # new
└── shiprocket_app/                   # unchanged: the low-level Shiprocket client and APIs
```

`shiprocket_app` stays as is: it is the tested low-level Shiprocket integration. The adapter translates between it and the neutral models.

### 2. Provider interface

```python
class LogisticsProvider(Protocol):
    code: str                              # "shiprocket", "ithink"

    async def quote(self, req: QuoteRequest) -> list[Quote]: ...          # serviceability + rates
    async def book(self, req: BookingRequest) -> Shipment: ...            # order + AWB + pickup (paid)
    async def cancel(self, shipment: Shipment) -> None: ...
    async def create_return(self, req: ReturnRequest) -> Shipment: ...
    async def track(self, shipment: Shipment) -> list[TrackingEvent]: ... # fallback when no webhook
    async def label(self, shipment: Shipment) -> str: ...                 # label / invoice URL
    def parse_webhook(self, headers: dict, body: dict) -> TrackingEvent: ...
```

Each `Quote` carries `provider`, `courier_id`, `courier_name`, `rate`, `cod_charge`, `etd_days`, `mode`, and the provider's own IDs needed to book that exact option.

### 3. Rate comparison flow (`GET /api/v1/logistics/quotes`)

```text
request ─► normalise ─► for each ENABLED provider ─┬─ cache hit (fresh) ──────────────► use
                                                   ├─ cache hit (stale) ─► use + refresh in background
                                                   └─ miss ─► call provider ┐
                                                                            │  all misses in PARALLEL
                                                                            │  (asyncio.gather)
                                                                            │  each with a time limit
                                                                            ▼
                                     merge all quotes ─► sort (price / speed / rating) ─► respond
                                     providers that timed out or failed ─► listed as "unavailable"
```

- **Normalise** before building the cache key: round weight **up** to the slab (0.5 kg), use volumetric weight (L×B×H/5000) when it's higher, and default the mode to "any".
- **Cache key:** `quote:{provider}:{pickup_pin}:{drop_pin}:{weight_slab}:{cod}:{mode}:{is_return}`.
- **TTL:** fresh for 1 h, stale-but-servable up to 6 h. A stale entry is returned immediately and refreshed in the background, so users rarely wait.
- **Per-provider time limit for quotes: 800 ms** (a separate setting from the 30 s booking timeout we use today).
- **Circuit breaker:** after 5 failures in 60 s, skip that provider for 2 minutes and report it as unavailable, so we never wait on a known-dead provider.
- **Only enabled providers** for the merchant are called.

### 4. Everything else goes to one provider

- **Book:** the merchant picks a quote, so we know the provider and courier. We call only that provider, then save a `shipments` row: `provider`, provider order / shipment / AWB IDs, quote, status.
- **Cancel, return, label, invoice, NDR:** look up the shipment and call only its provider.
- **Tracking:** each provider pushes status to `POST /api/v1/logistics/webhooks/{provider}` (Shiprocket: Settings → API → Webhooks, with an `x-api-key` token). We verify the token, call `parse_webhook`, and save a `tracking_events` row plus the latest status on the shipment. The tracking page reads our DB. Provider `track()` is only a fallback (a nightly sync, or for shipments with no recent webhook).

### 5. Caching backend: in-memory first, Redis when we scale out

- **Phase 1:** an in-process TTL cache behind the `RateCache` interface. Zero cost; fine for one backend instance.
- **Phase 2:** when we run more than one instance, switch to Redis behind the same interface (a free-tier managed Redis is enough for quote caching). No service code changes.

### 6. Pre-warming (Phase 2)

A nightly job pre-fetches quotes from each merchant's pickup PIN to that merchant's most-ordered destination PINs (from order history), for the common weight slabs. This makes even the "first" lookup of the day a cache hit, within provider rate limits.

### 7. Hosting

Shiprocket and iThink are India-based. Run `Scaleezy-Logistic` in a region close to them, because every uncached call and every webhook pays the network distance. The CRM backend currently runs on Render (Singapore) with the database in Mumbai; this service should not inherit that cross-region cost for provider calls if an India region is available.

### Latency budget (uncached rate comparison, 2 providers)

| Step | Budget |
|---|---|
| Our API + validation + normalisation | ~5 ms |
| Cache lookups (in-memory / Redis) | ~1 ms / ~5 ms |
| Provider calls in parallel (≈ slowest; Shiprocket measured ~200 ms) | ~200–300 ms, hard cap 800 ms |
| Merge + sort + serialise | ~5 ms |
| **Total** | **≈ 210–320 ms typical, ≤ ~820 ms worst case** |

Cached: **≈ 10–20 ms**, however many providers.

---

## Options Considered

### Option A: Keep provider-specific APIs; the frontend calls each one

| Dimension | Assessment |
|---|---|
| Complexity | Low now, grows with every provider |
| Cost | Free |
| Scalability | Poor: the frontend fans out and merges; every page knows every provider |
| Team familiarity | High (it's what we have) |

**Pros:** nothing to build up front.
**Cons:** no single merchant experience; the frontend changes for every new provider; no shared caching or timeouts; booking and tracking logic duplicated per provider.

### Option B: Unified layer, live parallel fan-out, no cache

| Dimension | Assessment |
|---|---|
| Complexity | Medium |
| Cost | Free |
| Scalability | Medium: latency ≈ slowest provider on **every** request; uses provider rate limits on every lookup |
| Team familiarity | High |

**Pros:** always-fresh quotes; simpler than C.
**Cons:** never faster than the slowest provider (~200–300 ms at best, worse on a bad day); provider rate limits become our ceiling as merchants grow; any provider slowness is felt by every user.

### Option C: Unified layer + cache + parallel fan-out + time limits + webhooks ✅ Chosen

| Dimension | Assessment |
|---|---|
| Complexity | Medium (the cache and circuit breaker are small; the adapter interface is the main work) |
| Cost | Free in Phase 1 (in-memory); free-tier Redis in Phase 2 |
| Scalability | High: cached ~10–20 ms; uncached ≈ slowest provider; adding providers barely changes either |
| Team familiarity | High: same FastAPI / async / route→controller→services pattern |

**Pros:** meets the latency targets; isolates provider failures; one API and one screen for merchants; a new provider = one adapter; protects provider rate limits.
**Cons:** quotes can be up to an hour old (re-confirmed at booking); a cache layer to operate; a webhook endpoint to secure and monitor.

### Option D: Our own rate engine (store couriers' rate cards, compute locally, like Shiprocket)

| Dimension | Assessment |
|---|---|
| Complexity | High |
| Cost | High effort; may need direct courier contracts |
| Scalability | Highest in theory |
| Team familiarity | Low |

**Pros:** sub-50 ms everywhere, no dependency on aggregator API latency.
**Cons:** **not feasible.** Aggregators don't expose couriers' raw rate cards or PIN coverage lists, and prices are account-specific. We'd be re-building Shiprocket. Revisit only if Scaleezy signs direct courier contracts.

---

## Trade-off Analysis

- **Freshness vs speed (B vs C).** Quotes change slowly (rate-card updates, fuel surcharge), and the price is re-confirmed at booking. A 1-hour fresh / 6-hour stale window gives near-instant answers for repeat routes. The cost is that a merchant may occasionally see a quote that differs slightly at booking. We accept that and show the confirmed price on the booking step.
- **Completeness vs latency.** With an 800 ms per-provider limit, a slow provider's options can be missing from a response. We choose to answer fast with what we have and label the missing provider, instead of making every merchant wait for the slowest one.
- **Simplicity vs future scale-out.** An in-memory cache is free and trivial but per-instance. Putting it behind a `RateCache` interface lets us move to Redis later without touching service code.
- **Building now vs later.** The adapter layer costs effort before the second provider exists. Doing it now (while Shiprocket is the only provider) is cheaper than retrofitting after the frontend depends on `/shiprocket/...` everywhere.

---

## Consequences

**Easier**

- Adding a provider: write one adapter and register it; no frontend change.
- One merchant experience: one quotes list, one booking flow, one tracking timeline.
- Resilience: a slow or failing provider degrades to "unavailable", not a broken page.
- Fast tracking: served from our DB, updated by webhooks.

**Harder**

- Maintaining a neutral data model that fits every provider (statuses, return flows and COD handling differ). Each adapter must map carefully, with tests per provider.
- Operating a webhook endpoint (security token, retries, idempotency on duplicate events).
- Cache correctness: invalidate on merchant pickup-location or account changes; keep TTLs sensible.

**To revisit**

- TTL values after we observe how often quotes change (log quote-at-browse vs price-at-booking differences).
- Redis (Phase 2) when we run more than one backend instance or need cross-instance pre-warming.
- Option D if Scaleezy gets direct courier contracts.

---

## Action Items

**Phase 1: layer + Shiprocket (no new infrastructure)**

1. [ ] Add `src/config/logistics_config.py` (enabled providers, quote timeout 800 ms, TTLs, weight slab 0.5 kg, circuit-breaker thresholds).
2. [ ] Create `src/logistics_app/` with neutral schemas, the `LogisticsProvider` protocol and `RateCache` (in-memory implementation).
3. [ ] Implement `ShiprocketProvider.quote()` over the existing serviceability service, with a quote-specific 800 ms time limit.
4. [ ] `GET /api/v1/logistics/quotes`: cache → parallel fan-out → merge/sort → `unavailable` list, plus per-provider timing in logs.
5. [ ] Circuit breaker per provider.
6. [ ] Tests: cache hit/miss/stale, parallel timing (fake slow provider), timeout, provider failure, circuit open/close.
7. [ ] Measure p50/p95 against the targets above with live Shiprocket.

**Phase 2: booking + tracking (first paid step)**

8. [ ] `shipments` and `tracking_events` tables; `book`, `cancel`, `label` for Shiprocket (AWB → pickup → label).
9. [ ] `POST /api/v1/logistics/webhooks/shiprocket` with token check and idempotent event storage; configure the webhook in the Shiprocket panel.
10. [ ] Tracking timeline endpoint reading our DB; nightly fallback sync via `track()`.

**Phase 3: second provider**

11. [ ] `IThinkProvider` (quote, book, cancel, return, track, webhook).
12. [ ] Frontend: switch the shipping screens to `/api/v1/logistics/...`; show the provider badge on each quote.
13. [ ] Redis `RateCache` and nightly pre-warming once we run more than one instance.

---

## Open Questions

1. **Whose provider account?** Today one Shiprocket API user lives in `.env`. Will each merchant connect their **own** Shiprocket / iThink account (their wallet, their rates), or will Scaleezy use **one master account** and bill merchants? This changes the cache key (`+ merchant_account`), credential storage (per merchant, encrypted) and the token cache (per account).
2. **iThink Logistics access:** confirm sign-up terms, API credentials, KYC or minimum-volume requirements, and their rate limits and webhook support.
3. **Hosting region** for `Scaleezy-Logistic` (see Decision §7).
4. **Sort default** for merchants: cheapest, fastest, or the provider's recommended courier.

---

## Appendix: How to reproduce the latency measurement

Run from the project root with the venv active. It logs in once, warms the connection, times 5 routes one after another, then the same 5 in parallel:

```python
import asyncio, time, statistics
from src.shiprocket_app.shiprocket_auth_app.services import shiprocket_auth_service as auth
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.config.shiprocket_config import ShiprocketEndpoints

ROUTES = [("500001", "560038"), ("500001", "110001"), ("500001", "400001"), ("500001", "700001"), ("500001", "600001")]

async def call(pick, drop):
    t = time.perf_counter()
    await auth.request("GET", ShiprocketEndpoints.COURIER_SERVICEABILITY,
                       params={"pickup_postcode": pick, "delivery_postcode": drop, "cod": 0, "weight": 0.5})
    return (time.perf_counter() - t) * 1000

async def main():
    await auth.get_token()
    await call(*ROUTES[0])                                   # warm-up
    seq = [await call(*r) for r in ROUTES]
    t = time.perf_counter(); await asyncio.gather(*(call(*r) for r in ROUTES))
    print(f"median {statistics.median(seq):.0f} ms; parallel {(time.perf_counter() - t) * 1000:.0f} ms vs {sum(seq):.0f} ms sequential")
    await auth.logout(); await shiprocket_http.close()

asyncio.run(main())
```
