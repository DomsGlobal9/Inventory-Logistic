# Scaleezy Logistics Backend
# ------------------------------

Asynchronous, high-performance logistics and multi-carrier management service for Scaleezy Boutique CRM, built with **FastAPI** and **Uvicorn**.

---

## 📁 Project Structure

```text
Scaleezy-Logistic/
├── src/
│   ├── main.py                # Entrypoint: app = create_app()
│   ├── app.py                 # create_app(): middleware, lifespan, root endpoint
│   ├── main_router.py         # Main router (/api/v1): common point for every feature router
│   ├── config/                # All configuration, named <topic>_config.py
│   │   ├── env_config.py      # Settings loaded from .env
│   │   ├── shiprocket_config.py  # Shiprocket base URL, endpoint paths, token TTL
│   │   ├── ithink_config.py   # iThink base / tracking URLs, endpoint paths
│   │   └── logistics_config.py   # Enabled partners, quote timeout
│   ├── core/                  # Shared infrastructure
│   │   └── database.py        # SQLite / JSON dataset helpers
│   ├── utils/                 # Shared helpers (formatters)
│   ├── pincode_app/           # Pincode feature
│   │   ├── route.py           # HTTP endpoints
│   │   ├── controller.py      # Request validation, error → HTTP mapping
│   │   ├── services.py        # Business logic, response shaping
│   │   ├── repository.py      # Data access (SQLite, LGD JSON, India Post API)
│   │   ├── models.py          # Table definitions
│   │   └── schemas.py         # Pydantic request/response models
│   └── shiprocket_app/        # All Shiprocket features
│       ├── shiprocket_router.py   # Shiprocket router (/shiprocket): common point for every shiprocket_<topic>_app
│       ├── shiprocket_client.py   # Shared Shiprocket HTTP client + errors
│       ├── shiprocket_errors.py   # Shiprocket error → HTTP error mapping (shared by controllers)
│       ├── shiprocket_parsers.py  # to_int / to_float / to_bool / to_str for Shiprocket's mixed types
│       ├── shiprocket_schemas.py  # Shared PageQuery / Pagination + parse_pagination, data_list, data_object
│       ├── shiprocket_auth_app/   # Login / logout / token cache
│       │   ├── route.py, controller.py, services.py
│       │   ├── repository.py      # Calls Shiprocket /auth/login and /auth/logout
│       │   ├── models.py          # Cached token (10-day validity)
│       │   └── schemas.py
│       ├── shiprocket_pickup_app/ # List / add pickup locations
│       │   ├── route.py, controller.py, services.py
│       │   ├── repository.py      # Calls Shiprocket /settings/company/pickup and /addpickup
│       │   └── schemas.py
│       ├── shiprocket_serviceability_app/  # Courier availability and rates between two PIN codes
│       │   ├── route.py, controller.py, services.py
│       │   ├── repository.py      # Calls Shiprocket /courier/serviceability/
│       │   └── schemas.py
│       ├── shiprocket_orders_app/ # Create / update / cancel / list orders, change pickup & delivery address, export
│       │   ├── route.py, controller.py
│       │   ├── services.py        # Maps our order body ↔ Shiprocket's flat billing_* / shipping_* fields, computes sub_total
│       │   ├── repository.py      # Calls Shiprocket /orders/*
│       │   └── schemas.py
│       ├── shiprocket_returns_app/     # Create / list return orders (customer → boutique)
│       ├── shiprocket_shipments_app/   # List shipments, shipment details (status code → name)
│       ├── shiprocket_products_app/    # Products catalogue + inventory per SKU
│       ├── shiprocket_account_app/     # Wallet balance, statement, weight discrepancies
│       └── shiprocket_countries_app/   # Countries, states/zones, PIN code localities
│           # each: route.py, controller.py, services.py, repository.py, schemas.py
│   ├── ithink_app/            # All iThink Logistics features
│   │   ├── ithink_router.py       # iThink router (/ithink): common point for every ithink_<topic>_app
│   │   ├── ithink_client.py       # Shared iThink HTTP client + errors (POST {"data": {...}} with credentials)
│   │   ├── ithink_errors.py       # iThink error → HTTP error mapping, "no data found" detection
│   │   ├── ithink_schemas.py      # Shared DateRange, Product, AwbResult, list helpers
│   │   ├── ithink_warehouse_app/  # States, cities, get / add warehouse
│   │   ├── ithink_rates_app/      # Pincode check, rate card by zone
│   │   ├── ithink_orders_app/     # Create (books AWB) / sync / list / count / AWBs / cancel / payment / track
│   │   ├── ithink_shipping_app/   # Label, manifest, invoice PDFs
│   │   ├── ithink_ndr_app/        # Failed delivery: reattempt or RTO
│   │   ├── ithink_remittance_app/ # COD remittance summary + shipments
│   │   └── ithink_store_app/      # Connected stores and their orders
│   ├── logistics_app/         # Provider-neutral layer: quotes across all partners + booking the chosen one
│   ├── inventory_app/         # ScaleEzy Inventory: parcel events in, bookings + statuses back (see below)
│   ├── boutique_app/          # CRM-B boutiques' pickup addresses: Scaleezy approves, we register with every partner
│   ├── store_app/             # Shops' stores: addresses registered with both partners by themselves (shared with boutiques)
│   └── wallet_app/            # Shipping wallets: prepaid money per shop / boutique, COD cash, our partner balances
├── frontend/                  # Vite + TypeScript UI for the API (see "Frontend" below)
├── resources/                 # Everything that isn't app code
│   ├── csv/                   # Pincode datasets (+ generated SQLite)
│   ├── json/                  # LGD / district datasets
│   ├── docs/                  # Dataset schema docs, Postman collection, adr/ (architecture decisions)
│   └── tests/                 # Test scripts
├── requirements.txt
└── README.md
```

To add a new feature (e.g. `shipments`, `tracking`), create `src/<name>_app/` with `route.py`, `controller.py`, `services.py` (plus `repository.py` / `models.py` / `schemas.py` if it needs them) and include its router in `src/main_router.py`.

### Security: API keys and rate limits

Every `/api/v1/...` call needs an API key in the `X-API-Key` header (or `Authorization: Bearer <key>`).
`src/core/access_guard.py` checks it before any route runs. Settings are in `.env` (see `.env.example`):

| Setting | Meaning |
|---|---|
| `LOGISTICS_API_KEYS` | Accepted keys, comma-separated. Each at least 32 characters (shorter ones are ignored). Make one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `LOGISTICS_MONEY_KEYS` | Keys that may also use `/api/v1/staff/money/...` and `/api/v1/staff/wallets/...` (add, take and pay out wallet money). Only for the Platform Console's server. Empty = those calls are refused (403) |
| `SUPERADMIN_CONSOLE_KEY` | ScaleEzy Super Admin's key for its private signed door, `/api/internal/superadmin/...` (`src/core/super_admin_door.py`). The same value on both servers, 32 letters or more. Empty = the door is closed |
| `ENVIRONMENT` | `production` makes keys mandatory. Must be set on our own server |
| `RATE_LIMIT_PER_MINUTE` | Calls per minute per key (default 1200: Inventory calls for every shop with one key) |
| `BOOKING_RATE_LIMIT_PER_MINUTE` | Charged calls per minute per key (default 60): `POST /logistics/shipments`, `/shiprocket/courier/assign-awb`, `/ithink/orders`, `/inventory/parcels/{id}/book-again`, a shop's `book-again` / `accept-price` |
| `AUTH_FAILURE_LIMIT_PER_MINUTE` | Wrong-key attempts per minute per address (default 20), so a key can't be guessed |
| `EVENTS_RATE_LIMIT_PER_MINUTE` | Inventory's parcel events per minute per address (default 300) |
| `CORS_ORIGINS` | Browser origins allowed to call the API (the admin screen) |

- **Answers:** `401` no or wrong key · `429` over a limit, with `Retry-After` (seconds) · `503` production with no key configured
  (the service refuses every call rather than running open).
- **Open:** `GET /` (health) and `/docs`. `/docs` has an **Authorize** button for the key.
  `POST /api/v1/inventory/events` needs no key: Inventory signs it with `INVENTORY_EVENTS_SECRET` instead. It is still rate limited.
- **Development:** with `LOGISTICS_API_KEYS` empty and not in production, the API is open and unlimited, as before.
- **Rotating a key:** set both keys (`old,new`), move callers to the new one, then remove the old one.
- **Limits are kept in memory** and hold for one server process (run one; the Inventory worker needs that anyway).
  With several processes or servers, each counts on its own: move the counters to Redis then.
- **Admin screen:** people sign in; see below. No key belongs in the page (`VITE_API_KEY` is gone: remove it from `frontend/.env.local`).
- Keys are never logged; logs name a key by a short hash.

```bash
python resources/tests/test_api_security.py   # offline: a stand-in app, no partner is called
python resources/tests/test_staff_login.py    # offline: signing in, owners and staff
```

### Running it as a container

`docker build -t logistics .` (the admin page must be built first, see below). Give the settings when it starts, with
`ENVIRONMENT=production` on a live server, and run **one** container. For a health check use `GET /api/v1/auth/state`: it reads the
database, `/` does not.

### Going live

The live server is `https://logistics-api.domsglobal.co`. **Every push to `main` goes live by itself** in about a minute; if its health
check fails, the old version comes back. Before a push:

- put any new setting on the server first (`.env` is not in the repo);
- build the admin page (`cd frontend && npm run build:admin`);
- list a new column of an existing table in `ADDED_COLUMNS` (`src/core/db.py`). A push that changes that file waits for the owner.

### The admin screen (`frontend/`)

For ScaleEzy's own staff, on a computer or a phone. **Live at `https://logistics-api.domsglobal.co/admin`**, served by this
same server from `src/admin_page/site/`. After changing anything in `frontend/`, rebuild it before pushing:
`cd frontend && npm run build:admin` (`test_admin_page.py` fails when the built page is older than the code).

| Menu | What is there |
|---|---|
| **Today** | Everything that needs a person, each with the button that settles it; our money at Shiprocket, iThink and the bank |
| **Parcels** | Shops' parcels, boutiques' shipments |
| **Wallets** | Every client's wallet: add a payment, pay online, correct, limits, move, share; payments to confirm; extra weight |
| **COD cash** | What each client is to be paid; reading iThink's payout |
| **Clients** | Boutique addresses to approve, shops, stores of shops |
| **Couriers** | Looking things up at Shiprocket and iThink, booking by hand |
| **Settings** | Margin, GST, limits, who pays Razorpay's fee, with who changed what |
| **People** | Who may sign in |

A page is a file in `<name>_app/` registered in `src/app.ts`. Write plain `<select>`, `<input type="date">` and `<input list>`:
`core/controls.ts` dresses them in our look. Forms, questions and lists: `core/ui.ts`.

### Signing in to the admin screen

People sign in with an email and a password (`src/staff_app`). Two kinds: an **owner** may do everything; **staff** do the daily
work, see wallets, and cannot change wallet money, settings or people. Owners add people on the **People** page.

**The first owner**, once, on the server:

| Setting | Meaning |
|---|---|
| `STAFF_FIRST_EMAIL` | Their email |
| `STAFF_FIRST_PASSWORD` | At least 12 letters. Used once: they choose their own at the first sign-in. **Forgotten and no other owner?** Put a new value here and restart: that account is an owner again with the new password |

- The address of the admin screen must be in `CORS_ORIGINS`.
- A sign-in lasts 12 hours, in one browser tab. Signing out, a new password or being switched off ends it at once.
- Five wrong passwords for an email from one address, and it has to wait (about 3 minutes for each next try).
- Passwords are kept as scrypt and sign-ins as a hash, so the database opens nothing.
- What a signed-in person does is written with **their** name: the server replaces whatever the page sends as `by`.
- Servers keep using `X-API-Key`. A key is not a person: it cannot see or change the accounts.
- On a development server without keys nobody signs in, as before.

### Logistics (all partners)

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/logistics/quotes` | Ask Shiprocket and iThink at the same time for the route (PIN → PIN, weight, COD, value); one list, cheapest first. `serviceable: false` when no courier delivers |
| POST | `/api/v1/logistics/shipments` | ⚠️ Book the chosen quote (`provider` + `courier_id`) with that partner only; charged by the partner. Shiprocket: create order → assign AWB. iThink: create order (books the AWB). `booked: false` + `message` when the order was created but no courier assigned. Once booked, the same call asks Shiprocket to collect the parcel and fetches the label (`label_url`, `pickup_requested`, `follow_up_problem`; never undoes the booking) |

The frontend's **Ship an order** page runs this flow: fill the order → *Check couriers* (both partners, by PIN code) → pick one → *Book*. A partner's couriers can only be booked when the pickup is known to it (Shiprocket pickup location / iThink warehouse ID).

```bash
python resources/tests/test_logistics_quotes.py    # --live also asks both partners
python resources/tests/test_logistics_booking.py   # offline only: nothing is booked
```

### Shipping wallet and safe booking

Shops and boutiques can pay for shipping from a prepaid wallet. **Off by default**: nothing changes for a shop until its
wallet is switched on. Booking is safe for everyone: an attempt is saved before the partner is asked, a timeout is
checked instead of sent again, and the other partner is tried only after a clear no.

In plain words, for the owner and staff: **[resources/docs/GUIDE.md](resources/docs/GUIDE.md)**.
Every case, the endpoints for the screens and the staff, the settings, and what to do before switching it on:
**[resources/docs/SHIPPING_WALLET.md](resources/docs/SHIPPING_WALLET.md)**.

```bash
python resources/tests/test_shipping_wallet.py   # offline: fake couriers; WALLET_TEST_DATABASE_URL for Postgres
```

### Pickup addresses that register themselves (shops and boutiques)

A courier collects only from an address registered with it. When an owner switches it on (admin page, **Settings**, *Register addresses with the couriers by themselves*; it asks first) a complete address is registered
with Shiprocket and iThink by itself (free), and can be used as soon as **one** of them can collect from it.
**Off by default:** details are kept and no partner is asked. It is kept in the database with who changed it, so no server setting is needed.

| Method | Endpoint | Who | Description |
|---|---|---|---|
| PUT | `/api/v1/inventory/shops/{client_id}/stores/{location_id}` | Inventory | `{name, contact_name, phone, email, address, pincode}`. The same again changes nothing. 400 says in words what to correct |
| GET | `/api/v1/inventory/shops/{client_id}/stores` | Inventory | `READY`, `IN_PROGRESS` or `ACTION_NEEDED`, a `message` for the shop, `changing` while a new address is on its way. No partner is named |
| DELETE | `/api/v1/inventory/shops/{client_id}/stores/{location_id}` | Inventory | The store was closed. The partners keep their copy; nothing uses it |
| GET | `/api/v1/staff/stores?show=todo` | Staff | What a person has to do (`waiting`, `ready`, `all`) |
| POST | `/api/v1/staff/stores/{id}/retry` · `/refresh` · `/phone-verified` · `/ask-shop` | Staff | Register again (optional iThink `state_id` / `city_id`), ask the partners now, the phone was verified, ask the shop to correct it |

- **A new address or phone** is a new registration; the old one is used until the new one is ready. Moving back uses the old one again.
- **A partner that is down** is asked again after 15 minutes, 30, 60 ... Staff are told after four tries, or at once when it refuses.
- **What may need a person:** Shiprocket may want the phone verified in its panel (its API has no call for it); we read the
  result every 15 minutes, or staff press *Phone is verified*. iThink approves each address itself.
- **iThink's city** is matched by name against its own list, also by the town's older name (PIN 520001 is "NTR" in the postal list,
  "Vijayawada" at iThink). No match: staff choose it.
- **Linked by hand** (`PUT .../pickups/{location_id}`) counts as ready and is never registered again, unless the address changes.
- **Boutiques:** with the switch on, their addresses need no approval; everything else below stays.

```bash
python resources/tests/test_store_registration.py   # offline: pretend partners; WALLET_TEST_DATABASE_URL for Postgres
```

### Boutique pickup addresses (CRM-B)

Every CRM-B boutique ships on Scaleezy's own Shiprocket and iThink accounts, so this service keeps the record of
which pickup address belongs to which boutique (tables `boutiques`, `boutique_pickups`). A boutique adds an address
→ **PENDING_APPROVAL** → Scaleezy staff approve it (with address registration switched on in Settings, nobody has to) → we register it with every partner (free) → **VERIFYING** →
**READY** once any partner can collect from it (or **REJECTED**, with a reason the boutique sees). Partner names:
`SCZ-<pickup id> <boutique>` in Shiprocket, `<boutique> (SCZ-<pickup id>)` in iThink.

Changing the address or phone of an approved pickup makes a **new version** (`replaces_id`) that goes through the
same steps; the old one keeps working until the new one is READY, then retires. Partners cannot edit a pickup.

| Method | Endpoint | Who | Description |
|---|---|---|---|
| PUT | `/api/v1/boutiques/{boutique_id}` | CRM | Register / rename a boutique (`boutique_id` = the CRM's fixed ID) |
| GET, POST | `/api/v1/boutiques/{boutique_id}/pickups` | CRM | List / add pickup addresses. **Answers never name a partner** |
| PATCH, DELETE | `/api/v1/boutiques/{boutique_id}/pickups/{id}` | CRM | Change / remove one (another boutique's is 404) |
| POST | `/api/v1/boutiques/{boutique_id}/pickups/{id}/default` | CRM | Make a READY one the default |
| GET | `/api/v1/boutiques/{boutique_id}/booking-pickup` | CRM server | Partner IDs to book from the default (or `pickup_id`) READY pickup. Never shown to a boutique |
| GET | `/api/v1/staff/pickups` · `/staff/pickups/{id}` | Staff | Every boutique's pickups (`status`, `boutique_id`), with each partner's side and any `problem` |
| POST | `/api/v1/staff/pickups/{id}/approve` · `/reject` | Staff | Approve (registers with the partners) / reject with a reason |
| POST | `/api/v1/staff/pickups/{id}/retry` · `/refresh` | Staff | Register again where a partner refused (optional iThink `state_id`/`city_id`) / ask iThink for its approval |
| POST | `/api/v1/staff/boutiques/{boutique_id}/pickups/import` | Staff | One-off move of a pickup the CRM registered itself (sends nothing to the partners) |

A background loop asks iThink every 15 minutes whether waiting warehouses are approved.

**Shipments.** Quotes come from the boutique's own ready pickup, and only from partners that can collect there. Each
option is an opaque `quote_id` (kept 30 minutes, table `boutique_quotes`): the boutique never learns the partner.
Booking names only the `quote_id`; every booking is kept under its boutique (table `boutique_shipments`). Order numbers
are unique, so one is never sent twice.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/boutiques/{id}/quotes` | Courier options (`delivery_postcode`, `weight`, sizes, `cod`, optional `pickup_id`); cheapest first |
| POST | `/api/v1/boutiques/{id}/shipments` | ⚠️ Book a `quote_id` (charged; booking rate limit). Refusal → 400 + `FAILED`; no answer → 504 + `UNKNOWN` |
| GET | `/api/v1/boutiques/{id}/shipments` · `/{sid}` | The boutique's shipments (`order_number` to find one) |
| POST | `/api/v1/boutiques/{id}/shipments/{sid}/check` | Settle an `UNKNOWN` booking by asking the partner |
| POST | `/api/v1/boutiques/{id}/shipments/{sid}/cancel` · `/pickup-request` | Cancel before collection / ask the courier again to collect |
| GET | `/api/v1/boutiques/{id}/shipments/{sid}/label` | The label **PDF itself** (not a partner link) |
| POST | `/api/v1/boutiques/{id}/shipments/refresh` | Ask the partners where moving parcels are (`ids`, or all); a parcel never moves back |
| GET | `/api/v1/staff/shipments` | Every boutique's shipments, with the partner details (staff) |
| GET | `/api/v1/boutiques/{id}/shipments/{sid}/manifest` | Handover sheet PDF, when the courier makes one (`has_manifest`; iThink) |
| POST | `/api/v1/boutiques/{id}/shipments/{sid}/failed-delivery` | After a failed attempt: `reattempt` (a day, optional new number / address) or `return` (a reason) (`can_retry_delivery`; both partners) |
| PUT | `/api/v1/boutiques/{id}/shipments/{sid}/delivery-address` | New address before collection, same PIN code (`can_change_address`; Shiprocket) |
| POST | `/api/v1/boutiques/{id}/shipments/{sid}/paid` | The customer paid: COD → prepaid (`can_mark_paid`; iThink) |
| GET | `/api/v1/staff/remittances/{date}` | iThink's COD payout for a day, matched to boutiques by AWB (staff) |

Messages a boutique sees never name a partner ("the courier partner" instead). Each shipment says what its courier can
do (`has_manifest`, `can_change_address`, `can_mark_paid`, `can_retry_delivery`); when it cannot, the answer is a 409 in
plain words. Return pickups are not offered yet. A boutique that pays from a wallet sees our price as `rate`; a booking its
wallet cannot pay answers 402 with the amount to add, and nothing is sent.

```bash
python resources/tests/test_boutique_pickups.py     # offline: in-memory database, fake partners
python resources/tests/test_boutique_shipments.py   # offline: nothing is booked or charged
```

### Recharging online (Razorpay), and a boutique's wallet

There is **one wallet and one book** for everyone (`src/wallet_app/ledger.py`); this part is the online payment on top, and
the calls the CRM and the **Boutiques → Wallets** page use for a boutique. Staff switch **charging** on per boutique; until
then bookings work as before and nothing is taken. With charging on, booking follows the shipment's own states:

| Shipment | Wallet |
|---|---|
| booking starts | **HOLD** the price shown in the quote. Not enough → **402** with what to add, before anything is saved or sent |
| `BOOKED` / moving | **CAPTURE**: the held money is spent |
| `FAILED` / `NOT_BOOKED` | **RELEASE**: it goes back |
| `UNKNOWN` | stays held until we find out (by ourselves, or `check`) |
| `CANCELLED` | RELEASE, or **REFUND** if it was spent |

The price is the courier's rate plus our margin and GST (set them to 0 for the exact rate). Every movement is a line that is
never changed or deleted, and `GET /staff/wallets/check` rebuilds every balance from the lines.

**Recharges:** a Razorpay order per recharge → Checkout in the browser → the money is added **once**, by whichever reports the
captured payment first: Checkout's handler (`/verify`: signature checked, then the payment fetched from Razorpay), the webhook
(signed), or a background check every 5 minutes of recharges still waiting (up to 48 hours). The smallest recharge is the
setting `min_recharge_paise` (₹500 now). Razorpay's fee is taken from what is added, unless `razorpay_fee_paid_by` is `scaleezy`.
A refund made in Razorpay's dashboard, or a lost dispute, is taken back from the wallet by itself (it needs the webhook).

| Variable (.env) | Use |
|---|---|
| `RAZORPAY_ENVIRONMENT` | `test` or `live`: which pair of keys is used. Anything else switches online recharges off |
| `RAZORPAY_TEST_KEY_ID`, `RAZORPAY_TEST_KEY_SECRET` | Test keys (`rzp_test_...`): no real money |
| `RAZORPAY_PROD_KEY_ID`, `RAZORPAY_PROD_KEY_SECRET` | Live keys (`rzp_live_...`) |
| `RAZORPAY_WEBHOOK_SECRET` | Empty = the webhook is off: payments are still found, refunds and disputes are **not** |
| `RAZORPAY_ALLOW_TEST_RECHARGES` | The live server refuses test mode, because test money would pay for real parcels. `true` allows it, to try it out |

Webhook URL for Razorpay's dashboard: `https://<logistics host>/api/v1/razorpay/webhook`, events `payment.captured`,
`order.paid`, `payment.failed`, `refund.processed`, `payment.dispute.created`, `payment.dispute.won`, `payment.dispute.lost`.
It needs no API key (it is signed instead).

| Method | Endpoint | Who | Description |
|---|---|---|---|
| GET | `/api/v1/boutiques/{id}/wallet` | CRM | Available, held, what can be spent, charging on/off, whether recharges are possible |
| GET | `/api/v1/boutiques/{id}/wallet/transactions` | CRM | Every movement, newest first (`limit`, `before_id`) |
| GET, POST | `/api/v1/boutiques/{id}/wallet/recharges` | CRM | List / start a recharge (`amount` ₹) → Razorpay order + Checkout options |
| POST | `/api/v1/boutiques/{id}/wallet/recharges/{rid}/verify` | CRM | Checkout's result (`razorpay_order_id`, `_payment_id`, `_signature`) |
| POST | `/api/v1/boutiques/{id}/wallet/recharges/{rid}/sync` | CRM | Ask Razorpay whether a waiting recharge was paid |
| same four | `/api/v1/inventory/shops/{client_id}/wallet/recharges...` | Inventory | The same for a shop |
| GET | `/api/v1/staff/wallets` · `/staff/wallets/check` | Staff | Every boutique's wallet / rebuild balances from the lines |
| PUT | `/api/v1/staff/wallets/{id}/enabled` | Staff | Charging on or off (`enabled`, `by`) |
| POST | `/api/v1/staff/wallets/{id}/adjustments` | Staff | Add (+) or take (−) money with a `reason` |
| POST | `/api/v1/razorpay/webhook` | Razorpay | Payment, refund and dispute events (signed with `RAZORPAY_WEBHOOK_SECRET`) |

`/staff/wallets` needs a key from `LOGISTICS_MONEY_KEYS`. The admin page builds its key into the page, so put a money key
there only on a computer or address nobody else can open.

The quotes answer also carries `wallet_enabled` and `wallet_available`.

```bash
python resources/tests/test_boutique_wallet.py      # offline: fake couriers and a fake Razorpay
```

### ScaleEzy Inventory

Built to Inventory's note of 28 Oct 2026, and only that. Inventory packs and weighs every parcel for shops that use
Logistics and sends it to us as a signed `parcel.ready` event (section 3). We book the courier straight away, then send
Inventory `BOOKED` with the label and every status change, plus the cash collected (section 4).

| Method | Endpoint | Description | Note |
|---|---|---|---|
| POST | `/api/v1/inventory/events` | **Inventory calls this.** Signed batch (`x-inventory-timestamp`, `x-inventory-signature` = HMAC-SHA256 of `timestamp.body`). Each event stored once by `id`, answered 2xx, then the courier is booked | 3 |
| PUT / DELETE | `/api/v1/inventory/shops/{client_id}` | Switch Logistics on / off for a shop **in Inventory** | 1, 6 |
| GET | `/api/v1/inventory/shops` | The shops we know (for the screens) | |
| PUT | `/api/v1/inventory/shops/{client_id}/pickups/{location_id}` | Link a shop's store (Inventory's `pickup.location_id`) to its Shiprocket pickup location and/or iThink warehouse, once per store | 5.3 |
| GET | `/api/v1/inventory/shops/{client_id}/products/{sku}` · `/products?skus=` · `/products/search?q=` | Products from Inventory | 2 |
| GET | `/api/v1/inventory/shops/{client_id}/products` (no `skus`) | Every active product of the shop, `limit` (≤ 100) a page; `next_cursor` → `cursor` for the next page; `updated_since` for only what changed | 2.2a |
| GET | `/api/v1/inventory/parcels` · `/parcels/{parcel_id}` | Parcels: `BOOKED`, or `NEEDS_ATTENTION` with the `problem` to fix | |
| POST | `/api/v1/inventory/parcels/{parcel_id}/book-again` | ⚠️ Charged. Only for a parcel that needed attention, once its problem is fixed | 3 |
| POST | `/api/v1/inventory/parcels/{parcel_id}/cash` | Cash on delivery has reached us: sends `cod_collected` | 4 |

How it runs:
- **Booking:** right after a parcel is stored, with the cheapest courier from the partners its store is linked to
  (only COD couriers for cash on delivery); if that partner clearly refuses, the other one. A parcel that cannot be
  booked shows why (store not linked, no PIN code, no email or HSN from Inventory, ...); fix it, then *book again*.
- **No clear answer** (a timeout, or a restart in the middle): the parcel is `UNKNOWN` and the partner is asked for our
  own order number until it is clear. It cannot be booked again before that.
- **Order numbers:** the partner gets `<dispatch number>-<8 characters>`, new for every attempt, because dispatch
  numbers start again in every shop and all shops share our one account.
- **A shop's own calls** are under `/api/v1/inventory/shops/{client_id}/...` (parcels, cancel, label, price, wallet, COD):
  see [SHIPPING_WALLET.md](resources/docs/SHIPPING_WALLET.md).
- **Updates to Inventory** are kept until accepted: sent in order per parcel, retried with growing gaps up to 12 times;
  a refusal (400 / 404) is not retried and shows as `failed_updates` on the parcel.
- **Statuses:** Shiprocket / iThink are asked every 30 min and their wording becomes Inventory's statuses
  (`src/inventory_app/partners.py`).
- **Storage:** `DATABASE_URL` (Postgres). Tables are created at startup. Empty = a local SQLite file (development only).
- Run one server process: the background loop runs in each process.

`.env`: see `.env.example` (`INVENTORY_*`, `DATABASE_URL`). Create the key pair with
`openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out inventory_private.pem`, put the private key in
`INVENTORY_JWT_PRIVATE_KEY` (one line, with `\n` where the line breaks are) and send the public key
(`openssl rsa -in inventory_private.pem -pubout`) with the issuer and key id to Inventory.

```bash
python resources/tests/test_inventory_integration.py   # offline: fake Inventory, fake partners, in-memory database
```

Frontend, **Inventory** group: *Parcels* (state, problem, courier, label; *Book again*; cash received),
*Link by hand* (store → Shiprocket pickup location / iThink warehouse, picked from your real lists) and
*Shops & products* (switch a shop on / off; all products of a shop, by SKU, search).

### Shiprocket

`.env` needs `SHIPROCKET_BASE_URL` (defaults to `https://apiv2.shiprocket.in/v1/external`), `USEREMAIL` and `USERPASSWORD` (a Shiprocket **API user**, not the main login).

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/shiprocket/auth/login` | Log in and cache the token (the token is never returned) |
| GET | `/api/v1/shiprocket/auth/status` | Session status and expiry (no Shiprocket call) |
| POST | `/api/v1/shiprocket/auth/logout` | Invalidate the cached token |
| GET | `/api/v1/shiprocket/pickup-locations` | List all pickup locations |
| POST | `/api/v1/shiprocket/pickup-locations` | Add a pickup location (`pickup_location` name must be unique) |
| GET | `/api/v1/shiprocket/serviceability` | Couriers, rates and delivery estimates between two PIN codes (pass `order_id`, or `cod` + `weight`) |
| POST | `/api/v1/shiprocket/courier/assign-awb` | ⚠️ Book a courier for a shipment: `{"shipment_id", "courier_id"}` (charged to the Shiprocket wallet) |
| POST | `/api/v1/shiprocket/courier/pickup` | Ask the courier to collect a booked shipment: `{"shipment_id"}` (free; for when booking's `pickup_requested` was false) |
| POST | `/api/v1/shiprocket/courier/label` | Label PDF of a booked shipment: `{"shipment_id"}` → `label_url` (free) |
| GET | `/api/v1/shiprocket/orders` | List orders (`page`, `per_page`, `search`, `from_date`, `to_date`, `filter_by` + `filter`, `sort`). `status` = `new`, `on_hold`, `ready_to_ship`, `pickup_scheduled`, `in_transit`, `delivered`, `cancelled`, `rto` or `returns` groups Shiprocket's status text and filters the latest 1000 orders |
| POST | `/api/v1/shiprocket/orders` | Create a custom order (status NEW; no courier, no charge). `sub_total` is computed if omitted; an item without `sku` gets one from its name (`Silk Saree - Maroon` → `SILK-SAREE-MAROON`) |
| PUT | `/api/v1/shiprocket/orders` | Update an order by `channel_order_id` (Shiprocket only changes items, payment, dimensions; before AWB) |
| GET | `/api/v1/shiprocket/orders/{order_id}` | Order details (404 if unknown) |
| POST | `/api/v1/shiprocket/orders/cancel` | Cancel orders: `{"order_ids": [...]}` |
| PATCH | `/api/v1/shiprocket/orders/pickup-location` | Change pickup location: `{"order_ids": [...], "pickup_location": "..."}` |
| PATCH | `/api/v1/shiprocket/orders/{order_id}/delivery-address` | Update the customer's delivery address |
| PATCH | `/api/v1/shiprocket/orders/delivery-address` | Same address for several orders: `{"order_ids": [...], "address": {...}}`. Returns per-order `updated` / `failed`; if none could be updated, returns the first error |
| POST | `/api/v1/shiprocket/orders/export` | Shiprocket emails a CSV of all orders to the API user |
| GET | `/api/v1/shiprocket/returns` | List return orders (`page`, `per_page`, `from_date`, `to_date`) |
| POST | `/api/v1/shiprocket/returns` | Create a return: `customer` (pickup) → `return_to` (boutique), items with optional `return_reason` |
| GET | `/api/v1/shiprocket/shipments` | List shipments (`page`, `per_page`, `sort`) |
| GET | `/api/v1/shiprocket/shipments/{shipment_id}` | Shipment details (404 if unknown) |
| GET | `/api/v1/shiprocket/products` | Products in Shiprocket's catalogue (`page`, `per_page`, `sort`, `sort_by`) |
| GET | `/api/v1/shiprocket/products/{product_id}` | Product details (404 if unknown or inactive) |
| GET | `/api/v1/shiprocket/inventory` | Stock per SKU: total / available / blocked |
| GET | `/api/v1/shiprocket/account/wallet` | Wallet balance |
| GET | `/api/v1/shiprocket/account/statement` | Wallet transactions (`page`, `per_page`, `from_date`, `to_date`) |
| GET | `/api/v1/shiprocket/account/discrepancies` | Weight discrepancies |
| GET | `/api/v1/shiprocket/countries` | Countries (India = 99) |
| GET | `/api/v1/shiprocket/countries/{country_id}/zones` | States / zones of a country |
| GET | `/api/v1/shiprocket/postcodes/{postcode}` | City, state and localities of a PIN code (404 if unknown) |

Shiprocket modules (`src/shiprocket_app/shiprocket_<topic>_app/`, included in `shiprocket_router.py`) call Shiprocket through `await shiprocket_auth_service.request(method, path, ...)` in their repository. It attaches the cached token, logs in automatically when needed (refreshing a day before the 10-day expiry), and if Shiprocket rejects the token with 401 it logs in again and retries once. Controllers map errors with `to_http_exception()` from `shiprocket_errors.py`.

Tests (offline by default; add `--live` to also call Shiprocket's free, read-only endpoints):

```bash
python resources/tests/test_shiprocket_auth.py
python resources/tests/test_shiprocket_pickup.py
python resources/tests/test_shiprocket_serviceability.py
python resources/tests/test_shiprocket_orders.py   # --live-write also creates, updates and cancels one real order
python resources/tests/test_shiprocket_returns.py
python resources/tests/test_shiprocket_shipments.py
python resources/tests/test_shiprocket_products.py
python resources/tests/test_shiprocket_account.py
python resources/tests/test_shiprocket_countries.py
```

### iThink Logistics

`.env` needs `ITHINK_ACCESS_TOKEN` and `ITHINK_SECRET_KEY` (optional `ITHINK_BASE_URL`, default `https://my.ithinklogistics.com/api_v3`; staging is `https://pre-alpha.ithinklogistics.com/api_v3`). Tracking goes to `api.ithinklogistics.com` automatically in production.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/ithink/states` | States (`country_id`, India = 101) |
| GET | `/api/v1/ithink/cities` | Cities of a state (`state_id`) |
| GET | `/api/v1/ithink/warehouses` | All warehouses of the account, approved first (`page`, `per_page`, `search`) |
| GET | `/api/v1/ithink/warehouses/{warehouse_id}` | One warehouse |
| POST | `/api/v1/ithink/warehouses` | Add a warehouse (free; iThink approves it) |
| GET | `/api/v1/ithink/pincode/{pincode}` | Which couriers serve a PIN (prepaid / COD / pickup) |
| GET | `/api/v1/ithink/rates/zones` | Rate card per zone from one pickup PIN |
| POST | `/api/v1/ithink/orders` | ⚠️ Create an order **and book a courier + AWB** (charged to the iThink wallet) |
| POST | `/api/v1/ithink/orders/sync` | Push an order to the iThink panel without a courier (shows under Stores → platform 21 "API"). Each item needs an `hsn_code` |
| GET | `/api/v1/ithink/orders` | Orders by `start_date` + `end_date`, `awb_numbers` or `order_no` (50 per `page`) |
| GET | `/api/v1/ithink/orders/count` | Order count in a date range (max 3 months) |
| GET | `/api/v1/ithink/orders/awbs` | AWBs created between `start` and `end` (max 30 minutes) |
| GET | `/api/v1/ithink/orders/track` | Tracking timeline (`awb_numbers`, max 10) |
| POST | `/api/v1/ithink/orders/cancel` | Cancel by AWB: `{"awb_numbers": [...]}` (max 100) |
| POST | `/api/v1/ithink/orders/update-payment` | COD → prepaid: `{"awb_number": "..."}` |
| GET | `/api/v1/ithink/shipping/label` | Label PDF URL (`awb_numbers`, `page_size` A4/A5/A6, `show_*` flags) |
| GET | `/api/v1/ithink/shipping/manifest` | Manifest PDF URL |
| GET | `/api/v1/ithink/shipping/invoice` | Invoice PDF URL |
| POST | `/api/v1/ithink/ndr` | Failed delivery: `reattempt` (needs a date) or `rto` (needs a remark) |
| GET | `/api/v1/ithink/remittances` | COD remittance summary for a `date` |
| GET | `/api/v1/ithink/remittances/details` | Shipments paid in that remittance |
| GET | `/api/v1/ithink/stores` | Connected stores (sales channels) |
| GET | `/api/v1/ithink/stores/platforms` | Platform IDs for the store order APIs |
| GET | `/api/v1/ithink/stores/orders` | Order numbers a channel pushed (`platform_id`, dates) |
| GET | `/api/v1/ithink/stores/orders/details` | Details of those orders (`platform_id`, `order_numbers`) |

iThink reports most errors as HTTP 200 with `"status": "error"`; the client turns them into errors, and "No data found" answers become empty lists. Wrong input comes back as 400 with iThink's message, rejected credentials as 502.

Tests (offline by default; `--live` also calls the free, read-only iThink endpoints; nothing is created or charged):

```bash
python resources/tests/test_ithink_apis.py
```

### Architecture decisions

- [Shipping wallet and safe booking](resources/docs/SHIPPING_WALLET.md): how it works, every case, endpoints, settings, and what to do before switching it on.
- [Logistics plan](resources/docs/LOGISTICS_PLAN.md): destination, rules, steps and target API for the multi-partner logistics layer (Shiprocket, iThink Logistics, more later).
- [ADR-001: Multi-provider logistics layer](resources/docs/adr/ADR-001-multi-provider-logistics-layer.md): one provider-neutral `logistics_app` (Shiprocket, iThink, more later) with cached, parallel rate comparison (~10–20 ms cached, ≈ 300 ms uncached), single-provider booking/tracking, and webhook-based tracking. Status: Proposed.

### Frontend

Minimal Vite + TypeScript UI (no framework) for every endpoint above. It calls the backend at `http://127.0.0.1:8001`; override with `VITE_API_BASE_URL` in `frontend/.env.local`.

```bash
cd frontend
npm install
npm run dev
```

```text
frontend/src/
├── main.ts                    # Entrypoint: mounts the app
├── app.ts                     # Layout + hash router; register new pages here
├── config/env_config.ts       # API base URL
├── core/                      # Shared: http.ts (fetch + errors), dom.ts (element builder), components.ts (UI pieces, openModal), pagination.ts (pager)
├── styles/main.css
├── health_app/                # Backend online/offline badge (GET /)
├── pincode_app/               # types.ts, api.ts, page.ts
└── shiprocket_app/
    ├── shiprocket_auth_app/           # Session status, log in / log out
    ├── shiprocket_pickup_app/         # List / add pickup locations
    ├── shiprocket_serviceability_app/ # Couriers and rates
    ├── shiprocket_orders_app/         # page.ts (status tabs, table, create/export) + order_form.ts (create / edit popup) + order_detail.ts (details popup: edit, cancel, pickup, address)
    ├── shiprocket_returns_app/        # page.ts (list) + return_form.ts (create popup)
    ├── shiprocket_shipments_app/      # list + details popup
    ├── shiprocket_products_app/       # products (+ details popup) and inventory
    ├── shiprocket_account_app/        # wallet, statement, weight discrepancies
    └── shiprocket_countries_app/      # PIN code lookup, countries & states
```

Each feature folder mirrors the backend: `types.ts` (response shapes), `api.ts` (HTTP calls), `page.ts` (UI).

---

## 💰 Prices and GST

In plain words, with everything else a client or staff member needs to know: **[the simple guide](resources/docs/GUIDE.md)**.

### What the client pays

**Courier's rate + our margin (₹10) + GST**, as one final number (`rules.price` in `src/wallet_app/rules.py`). The cash-on-delivery
fee is already in the courier's rate. The price shown is the price charged, for 30 minutes.

### GST, by courier partner

GST (18%) is added only where the partner's amount does not have it already. Each partner has its own setting.

| | iThink | Shiprocket |
|---|---|---|
| Setting | `ithink_rate_includes_gst` = **yes** | `shiprocket_rate_includes_gst` = **no** |
| Why | Its answers: rate = (freight + 7.5% + COD fee) × 1.18, on 36 of 36 rows (11 December 2026) | Its answers do not say. **Check an invoice** |
| GST is added on | Our margin | The rate and our margin |
| Example | 148.73 + 10 + 1.80 = **₹160.53** | 247.22 + 10 + 46.30 = **₹303.52** |

### Returns and extra weight

| Charge | iThink | Shiprocket |
|---|---|---|
| Came back undelivered | The forward rate without the COD fee (it answers 0, so this is our estimate; `return_percent`) | Its `rto_charges` + GST |
| Extra weight | The amount on its bill | The amount on its bill + GST |

### Changing it

Admin page → **Settings**, or `PUT /api/v1/staff/money/settings`. No deploy. New prices only: a price already set aside stays.

---

## 👥 User flows

Who does what, step by step. This service has no screens for shops or boutiques: shops use **ScaleEzy Inventory**, boutiques
use **CRM-B**, and staff use the **Platform Console**; their servers call this one. The API is ready; Inventory has
its screens, CRM-B's wallet screens are still to be built. **Wallets are off until staff switch them on.** With no wallet, skip every step marked 💰; the rest is the same.

`S` = `/api/v1/inventory/shops/{client_id}` · `M` = `/api/v1/staff/money` · `B` = `/api/v1/boutiques/{boutique_id}`

```mermaid
flowchart TD
    P[Shop packs the order] --> H{"💰 Enough in the wallet?"}
    H -- no --> WM[Waits for the shop's money]
    WM -- shop recharges --> H
    H -- "yes: price set aside" --> A[Ask the cheapest courier's partner]
    A -- yes --> BK["Booked: price charged, label ready"]
    A -- "a clear no" --> O{Another partner?}
    O -- yes --> A
    O -- no --> FIX["Needs attention: money free again"]
    O -- "our account is empty" --> WS[Waits for ScaleEzy]
    WS -- we recharge --> A
    A -- no answer --> U["Checking: never sent twice"]
    U -- it was booked --> BK
    U -- it was not --> A
    FIX -- fixed, book again --> H
    BK --> T[Picked up, on the way, delivered]
    BK -- cancelled before pickup --> R["Full price back"]
    T -- could not deliver --> F{Try again or return?}
    F -- try again --> T
    F -- return --> RT["Back at the shop: return charge"]
    T -- lost --> L["Shipping charge back, goods claimed"]
```

### A. ScaleEzy staff: start a shop

1. Switch Logistics on for the shop: `PUT S`.
2. Its stores register themselves (switched on in Settings); staff see only those with something to do: Clients, *Store
   addresses*. Or link one by hand: `PUT S/pickups/{location_id}`. Until then its parcels say "ScaleEzy is setting up courier pickups".
3. 💰 Open its wallet and switch it on: `PUT M/wallets/by-owner`, then `PATCH M/wallets/{id}` with `enforced: true`.
4. 💰 If needed, give it its own margin (`POST M/margins`) or extra limit (`PATCH M/wallets/{id}`).

### B. 💰 Shop owner: recharge the wallet

**Online (a few seconds):**

1. Enter an amount (at least ₹500): `POST S/wallet/recharges`. The answer opens Razorpay's payment window.
2. Pay by UPI, card or bank there. The screen sends Razorpay's result to `.../{id}/verify`, and the money is in the wallet.
3. Closed the window, lost the internet? We ask Razorpay ourselves every 5 minutes; a *Check* button (`.../{id}/sync`) asks now.

**By bank transfer (staff confirm):**

1. Pay ScaleEzy, then enter the amount and the payment's UTR number: `POST S/wallet/bank-recharges`. It waits as `PENDING`.
2. Staff see the money in the bank and confirm: `POST M/recharges/{id}/confirm`. Wrong number: `/reject`, and it can be entered again.

Either way, parcels that waited for money book by themselves, oldest first, and the statement shows every line: `GET S/wallet/entries`.

### C. Packer: send an order

1. Pick and pack in Inventory: choose the box, type the real weight.
2. 💰 See the final price before closing the box, and whether the wallet has enough: `POST S/shipping-price`.
3. Press **Packed**. Inventory sends the parcel here as a signed `parcel.ready` event.
4. 💰 The price is set aside. The cheapest courier that serves the PIN is booked, usually within seconds.
5. Print the label, `GET S/parcels/{id}/label`, and stick it on the box.
6. The courier collects. It did not come: ask again, `POST S/parcels/{id}/pickup-request`.

**Or the shop picks the courier** (Inventory sends `choose_courier: true`): after step 3 the parcel waits in the
`to_book` tab. `GET S/parcels/{id}/prices` shows every courier, cheapest first; 💰 `POST S/parcels/{id}/book` books the one picked.

### D. Shop: a parcel that was not booked

The list is `GET S/parcels?tab=to_fix`. `message` says what is wrong and `can` says which buttons to show.

| What the shop sees | What it does |
|---|---|
| Something is missing (PIN code, phone, email, HSN code), or no courier serves the PIN | Fixes the order. Parcel details are sent once, so it cancels this parcel (`/cancel`) and packs it again. If nothing in the parcel was wrong: `POST S/parcels/{id}/book-again` |
| 💰 "Add ₹21 or more to your shipping wallet" | Recharges (flow B). The parcel goes by itself. Or cancels it and unpacks the box |
| 💰 "Sending this parcel now costs ₹80 (it was ₹60)" | It waited over a day and the price went up. `POST .../accept-price`, or cancel |
| "Checking with the courier" | Nothing. We ask the courier until it is clear; it is never booked twice |
| "Booking is delayed. ScaleEzy is on it" | Nothing. Our own courier account is short, not the shop's wallet |

### E. Shop: after booking

1. **On the way:** statuses come every 30 minutes and go to Inventory: picked up, in transit, out for delivery, delivered.
   `GET S/parcels/{id}` has the timeline.
2. **Cancel before pickup:** `POST .../cancel`. 💰 The full price comes back once the courier confirms.
3. **Cancel after pickup:** not possible. It can only come back as a return.
4. **Wrong address** (before pickup, same PIN code): `PUT .../delivery-address`. Another PIN code: cancel and pack again.
5. **Delivery failed:** `POST .../failed-delivery`, either *try again* (choose a day) or *return* (say why).
6. **Came back:** 💰 the return charge shown at packing is taken. The shop puts the pieces back on the shelf.
7. **Lost or damaged:** 💰 the shipping charge comes back. Staff claim the goods, and a paid claim is owed to the shop.
8. **The courier found more weight:** 💰 the difference is charged with the courier's proof. The shop can dispute it for 3 days:
   `POST S/wallet/weight-charges/{id}/dispute`. Won: the money comes back.

Not every courier can do all of this; `can` in the answer says which.

### F. Cash on delivery

1. The courier collects the cash from the customer and pays it to ScaleEzy's bank.
2. Staff record it: `POST M/cod/import/{day}` (iThink, once the money is in our bank) or `POST /api/v1/inventory/parcels/{id}/cash`.
   Inventory then marks the order as paid.
3. Staff send the shop its money and enter the transfer: `POST M/cod/{wallet_id}/payouts`. Only what has reached us can be paid.
4. The shop sees expected, received, paid and late: `GET S/cod`.
5. The customer paid the shop another way: `POST S/parcels/{id}/paid`, and the courier collects nothing.

This cash is never mixed into the wallet. A shop's shipping debt is taken from it only if the shop agreed.

### G. Boutique (CRM-B)

1. Add a pickup address: `POST B/pickups`. Staff approve it (or nobody, with address registration switched on in Settings), and it turns `READY` once a partner can collect there.
2. On an order, enter the box and weight and compare couriers: `GET B/quotes`. 💰 The prices are ours, all included.
3. Choose one and book: `POST B/shipments`. 💰 Too little in the wallet: it says how much to add, and nothing is sent.
4. Print the label, follow the parcel, cancel, try again or return: `B/shipments/{id}/...`.
5. No answer from the courier: the shipment is `UNKNOWN`. We settle it by ourselves after 5 minutes, or press *check*.
6. 💰 Recharge as a shop does (flow B), and see every movement: `B/wallet`, `B/wallet/transactions`.

A boutique always chooses its courier. A shop chooses when Inventory sends `choose_courier: true`; otherwise the cheapest is booked.

### H. ScaleEzy staff: every day

1. **What needs a person:** `GET M/issues`. Everything below also lands there.
2. 💰 **Bank recharges to confirm:** `GET M/recharges?state=PENDING`, oldest first. Online ones need nobody.
3. **Our courier accounts:** `GET M/accounts`. Under 3 days of spending is a warning, under 1 day is urgent. After recharging
   Shiprocket or iThink, say so (`POST M/accounts/{account}/recharge`): waiting parcels then book by themselves.
4. **Parcels waiting for us:** recharge, or approve a dearer courier with `POST M/parcels/{id}/approve-extra`.
5. **Still unclear after an hour:** look in the partner's panel and say which it is: `POST M/parcels/{id}/decide`.
6. 💰 **Extra weight, disputes, refunds, claims:** `POST M/parcel/{id}/weight-charge`, `/refund`, `/claim-paid`;
   `POST M/weight-charges/{id}/decide`.
7. 💰 **A mistake:** never edited. Add a second line with a reason (`POST M/wallets/{id}/corrections`), or move money that went to the
   wrong shop (`/move`).
8. **After each night:** look at what the 2:00 check found: books that do not add up, bills that differ, late cash, a double booking.

### I. A shop leaves

1. All its parcels must be finished and its disputes decided; until then `DELETE S` is refused, with the reason.
2. `DELETE S` switches Logistics off.
3. 💰 Money left in the wallet, or owed, goes on the staff list. Settle it outside, then bring the wallet to zero: `POST M/wallets/{id}/settle`.

What happens in every single case, with the tests: [SHIPPING_WALLET.md](resources/docs/SHIPPING_WALLET.md).

---

## ⚙️ Prerequisites

- **Python 3.10+** installed
- Terminal: PowerShell, Command Prompt, or Bash

---

## 🚀 Setup and Installation

### 1. Navigate to the Project Directory

```bash
cd C:\Project_folder\Scaleezy\Scaleezy-Logistic
```

Replace the example path with your actual project directory.

### 2. Create and Activate the Virtual Environment

**Windows — PowerShell:**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then activate the environment again.

**Windows — Command Prompt:**

```cmd
python -m venv venv
venv\Scripts\activate.bat
```

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install Dependencies

If `requirements.txt` already contains the project dependencies, run:

```bash
pip install -r requirements.txt
```

Otherwise, install the required packages:

```bash
pip install fastapi "uvicorn[standard]" httpx pydantic-settings
```

To save the currently installed packages to `requirements.txt`:

```bash
pip freeze > requirements.txt
```

---

## 🏃 Running the Development Server

Make sure the virtual environment is activated and your terminal is in the project root directory (`Scaleezy-Logistic/`).

Start the server using:

```bash
uvicorn src.main:app --reload --port 8001
```

If the `uvicorn` command is not recognized, use:

```bash
python -m uvicorn src.main:app --reload --port 8001
```

### Command Explanation

- `src.main:app` — Loads the `app` instance from `src/main.py`.
- `--reload` — Automatically restarts the development server when code changes.
- `--port 8001` — Runs the logistics backend on port `8001`, separate from the main CRM backend if it uses port `8000`.

When the server starts successfully, the terminal should display a message indicating that Uvicorn is running on `http://127.0.0.1:8001`.

---

## 🌐 API Verification and Documentation

Once the server is running, open the following URLs in your browser.

| Endpoint | URL | Description |
|---|---|---|
| Root / Health Check | http://127.0.0.1:8001/ | Checks the root endpoint, if implemented |
| Swagger UI | http://127.0.0.1:8001/docs | Interactive API documentation for testing endpoints |
| ReDoc | http://127.0.0.1:8001/redoc | Alternative API documentation interface |
| OpenAPI Schema | http://127.0.0.1:8001/openapi.json | API schema in JSON format |

**Note:** These URLs are available when the server is running. The root endpoint is defined in `src/app.py` for the health check URL to return a successful response. Swagger UI, ReDoc, and OpenAPI are available by default unless disabled in the FastAPI configuration.

---

## 🛑 Stopping the Server

To stop the development server, press:

```text
Ctrl + C
```

in the terminal where the server is running.

---

## 🔧 Troubleshooting

### Port 8001 Is Already in Use

Run the server on another port:

```bash
python -m uvicorn src.main:app --reload --port 8002
```

### Module or Dependency Not Found

Ensure the virtual environment is activated and install dependencies:

```bash
pip install -r requirements.txt
```

### Uvicorn Command Not Found

Run Uvicorn through Python:

```bash
python -m uvicorn src.main:app --reload --port 8001
```

### Server Starts but API Documentation Does Not Open

Confirm that the server started without errors and that the FastAPI application has not disabled the documentation endpoints.

---

## 📝 Development Notes

- Use the `--reload` option for local development only.
- Keep dependencies listed in `requirements.txt` so other developers can set up the project consistently.
- Do not commit virtual environment folders such as `venv/` to version control.
- Configure environment variables and secrets separately when required; do not commit credentials to the repository.
