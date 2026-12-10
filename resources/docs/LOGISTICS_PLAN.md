# Scaleezy Logistics: Plan

## Destination

One **Scaleezy Logistics API** that lets every merchant (boutique):

1. Check whether a PIN code is serviceable
2. Compare shipping rates across **all delivery partners**
3. Book a shipment
4. Track it in real time
5. Handle returns and cancellations

**Zero subscription fees**: merchants pay only per shipment, from their prepaid wallet with ScaleEzy
([SHIPPING_WALLET.md](SHIPPING_WALLET.md)). ScaleEzy recharges the partner accounts.

| Delivery partner | Status |
|---|---|
| Shiprocket | ✅ Connected (quotes) |
| iThink Logistics (<https://my.ithinklogistics.com>) | ✅ Connected (quotes) + all other iThink APIs under `/ithink` |
| More partners | Later: one new connector each |

---

## Rules we follow

- The frontend talks **only** to `/api/v1/logistics/...`, never to a provider directly.
- **One connector per partner** in `src/logistics_app/providers/`.
- **Quotes:** ask all partners **at the same time**, each with an **800 ms** limit. A slow or broken partner is shown as unavailable; it never blocks the others.
- **Booking, tracking, cancel:** only the partner that owns the shipment.
- **Tracking** comes from partner **webhooks** saved in our database.
- **For now:** one Scaleezy account per partner, with credentials in `.env`.

Details: [ADR-001](adr/ADR-001-multi-provider-logistics-layer.md).

---

## Where we are

| Done | Notes |
|---|---|
| Shiprocket integration (`src/shiprocket_app/`) | 26 Shiprocket APIs (auth, pickup, serviceability, orders, returns, shipments, products, account, countries) |
| `logistics_app` + `GET /logistics/quotes` | Shiprocket + iThink connectors, parallel calls, 1.5 s limit per partner |
| `POST /logistics/shipments` + "Ship an order" page | Order → couriers from both partners by PIN → pick → book with that partner |
| iThink integration (`src/ithink_app/`) | All 24 iThink APIs: rate check (in quotes), pincode check, warehouses, zone rates, orders, tracking, label/manifest/invoice, NDR, remittance, stores |

---

## Steps

### Step 1: iThink connector (quotes) ✅
- [x] iThink API credentials in `.env` (`ITHINK_ACCESS_TOKEN`, `ITHINK_SECRET_KEY`)
- [x] Read iThink API docs
- [x] `providers/ithink_provider.py`, enabled in `src/config/logistics_config.py`
- [x] **Done:** `/logistics/quotes` shows Shiprocket and iThink couriers together, cheapest first

### Step 2: Frontend uses the common API ✅
- [x] "Compare rates" and "Ship an order" call `/logistics/quotes`, with a partner badge on each courier
- [x] **Done:** the merchant compares all partners on one screen, inside the order flow

### Step 3: Booking (first paid step)
- [x] `POST /logistics/shipments`: book the chosen quote with that partner only (Shiprocket: create order → assign AWB; iThink: create order with courier). Offline-tested; not yet run live
- [ ] Save the shipment in our database (partner, partner IDs, AWB, status)
- [ ] Request pickup, then label / invoice / manifest
- [ ] **Done when:** one real parcel is booked and labelled (needs wallet balance)

### Step 3b: Shipping wallet and safe booking ✅ built 10 Dec, offline-tested, switched off
- [x] Ledger: recharge, hold, charge, release, correct; lines can never be changed
- [x] Safe booking: attempts saved first, `UNKNOWN` settled by asking the partner, restart check, the other partner after a clear no
- [x] Wallet in booking for shops and boutiques; both waiting states; books by itself after a recharge
- [x] Later charges: return, extra weight with disputes, refunds; nightly check of the books and the partners' bills
- [x] COD cash per shop: expected, received, paid out
- [x] Online recharges with Razorpay, for shops and boutiques (tried in Razorpay's test mode); one book for both
- [ ] Screens: in Inventory and the Platform Console (the sales session)
- [ ] Amounts confirmed by the owner, GST by the CA, one real parcel tried, then switched on shop by shop

### Step 4: Tracking
- [ ] `POST /logistics/webhooks/{partner}`: receive status updates (Shiprocket, then iThink)
- [ ] `GET /logistics/shipments/{id}/tracking`: timeline from our database
- [ ] **Done when:** the status updates on its own, without refreshing from partners

### Step 5: Cancel, returns, failed delivery
- [x] Cancel, failed delivery, pickup again, address, paid, label, handover sheet, for Inventory's shops and for boutiques
- [ ] `POST /logistics/shipments/{id}/cancel`
- [ ] `POST /logistics/returns` (return pickup)
- [ ] NDR: list failed deliveries, re-attempt or return

### Step 6: Speed (only if needed)
- [ ] Warm up partner logins and connections at startup
- [ ] Cache quotes for repeated routes (~10–20 ms)
- [ ] Skip a partner for a few minutes when it keeps failing
- [ ] Redis, when we run more than one server

---

## Target API

| Method | Endpoint | Step |
|---|---|---|
| GET | `/api/v1/logistics/quotes` | ✅ (Shiprocket) · 1 (iThink) |
| POST | `/api/v1/logistics/shipments` | ✅ 3 |
| GET | `/api/v1/logistics/shipments/{id}` | 3 |
| GET | `/api/v1/logistics/shipments/{id}/label` | 3 |
| GET | `/api/v1/logistics/shipments/{id}/tracking` | 4 |
| POST | `/api/v1/logistics/webhooks/{partner}` | 4 |
| POST | `/api/v1/logistics/shipments/{id}/cancel` | 5 |
| POST | `/api/v1/logistics/returns` | 5 |

---

## Needed from you

1. **iThink API credentials** in `.env` (Step 1)
2. **Wallet balance** on the partner used for the first real booking (Step 3)
3. **Decided 10 Dec:** one Scaleezy account per partner, and a prepaid wallet per shop. Own accounts may come later for big shops.

## Not now

International shipping, marketplace listings/channels, bulk imports, QC products.
