# Logistics backend structure and file map

**Since this snapshot (10 Dec 2026):** `src/wallet_app/` and the safe booking files of `src/inventory_app/` were added, see
below and [SHIPPING_WALLET.md](SHIPPING_WALLET.md). API keys are required now, so problem 1 at the end is solved.

Snapshot of commit `c8b5b58` on branch `feat/ithink-apis`. Purposes come from each file's own header, or from its class and function names where it has no header, plus a direct read of the wiring files. Not every line was read, so treat a one-line purpose as a guide.

This is a separate project from the CRM: **FastAPI**, not Django, with its own git repository.

## The size, in plain numbers

184 tracked files outside `frontend/`.

| What | Files | Lines |
|---|---:|---:|
| Application Python | 131 | 8,092 |
| Tests | 14 | 2,556 |
| `__init__.py` | 27 | n/a |
| Data files (pincode CSV, SQLite, JSON) | 5 | 55 MB in total |
| Docs, config | 7 | n/a |

70 API routes, all under `/api/v1`.

**Commented-out code:** a pattern search found effectively none. The 2 matches were sentences of prose. There are 158 `#` lines in all, about 2% of the application files.

## How a request travels

1. `src/main.py` creates the app through `src/app.py`.
2. `src/main_router.py` sends the URL to a feature's router.
3. `route.py` declares the endpoint.
4. `controller.py` turns errors into HTTP responses.
5. `services.py` applies the logic.
6. `repository.py` calls the partner's API or the database.

## The five files every feature repeats

20 features follow this same pattern. They are not listed again below, unless a file is unusual.

| File | Purpose |
|---|---|
| `route.py` | The endpoints |
| `controller.py` | Request handling, and turning errors into HTTP responses |
| `services.py` | Business logic and shaping responses |
| `repository.py` | Calls the partner's API or the database |
| `schemas.py` | Request and response shapes, with validation |
| `__init__.py` | Marks the folder as a package |

## Top-level folders

| Folder | What it is |
|---|---|
| `src/` | The application |
| `src/config/` | Settings and partner endpoint lists |
| `src/core/` | Database connections |
| `src/utils/` | Small shared helpers |
| `src/pincode_app/` | Pincode lookup |
| `src/shiprocket_app/` | Everything that talks to Shiprocket (10 features) |
| `src/ithink_app/` | Everything that talks to iThink Logistics (7 features) |
| `src/logistics_app/` | One layer over both partners: quotes and booking |
| `src/inventory_app/` | Integration with ScaleEzy Inventory |
| `src/boutique_app/` | CRM-B boutiques: pickup addresses and shipments |
| `src/store_app/` | Shops' stores; registering pickup addresses with both partners, for shops and boutiques (`registration.py`) |
| `src/wallet_app/` | Shipping wallets, COD cash, our partner balances |
| `resources/` | Data files, docs and tests |
| `frontend/` | The React frontend, not covered here |

## Project root and src/

| File | Purpose |
|---|---|
| `requirements.txt` | Python packages |
| `README.md` | Setup, structure and API notes |
| `src/main.py` | Entry point: creates the app |
| `src/app.py` | Startup and shutdown, CORS, the root endpoint |
| `src/main_router.py` | Connects every feature under `/api/v1` |

## src/config/

| File | Purpose |
|---|---|
| `env_config.py` | Reads all settings from `.env` |
| `shiprocket_config.py` | Shiprocket URLs and token lifetime |
| `ithink_config.py` | iThink URLs |
| `inventory_config.py` | ScaleEzy Inventory URLs |
| `logistics_config.py` | Which partners are asked for quotes |
| `order_config.py` | Highest allowed price per item. **See problem 2** |

## src/core/ and src/utils/

| File | Purpose |
|---|---|
| `core/db.py` | The main database: Postgres in production, SQLite in development. Creates tables at startup |
| `core/database.py` | Opens the pincode SQLite file and loads JSON data |
| `utils/formatters.py` | Tidies names and coordinates |

## src/pincode_app/

Pincode lookup, using local data and India Post. It has the five standard files, plus `models.py` (table definitions).

## src/shiprocket_app/

Files shared by all its features:

| File | Purpose |
|---|---|
| `shiprocket_router.py` | Connects the features under `/shiprocket` |
| `shiprocket_client.py` | The HTTP client and its errors |
| `shiprocket_errors.py` | Turns Shiprocket errors into HTTP errors |
| `shiprocket_parsers.py` | Converts Shiprocket's mixed value types |
| `shiprocket_schemas.py` | Shared paging and response helpers |

Features, each with the five standard files:

| Folder | What it does |
|---|---|
| `shiprocket_auth_app/` | Sign in and out. Also `models.py`, the token held in memory |
| `shiprocket_account_app/` | Wallet balance, statement, weight discrepancies |
| `shiprocket_countries_app/` | Countries, zones, postcode details |
| `shiprocket_courier_app/` | Assigns a courier and tracking number (AWB) |
| `shiprocket_orders_app/` | Create, update, cancel, list and export orders. The largest (359-line `services.py`) |
| `shiprocket_pickup_app/` | List and add pickup locations |
| `shiprocket_products_app/` | Products and inventory |
| `shiprocket_returns_app/` | List and create returns |
| `shiprocket_serviceability_app/` | Which couriers serve a route, and at what rate |
| `shiprocket_shipments_app/` | List shipments and their details |

## src/ithink_app/

Files shared by all its features:

| File | Purpose |
|---|---|
| `ithink_router.py` | Connects the features under `/ithink` |
| `ithink_client.py` | The HTTP client and its errors |
| `ithink_errors.py` | Turns iThink errors into HTTP errors |
| `ithink_schemas.py` | Shared shapes and list helpers |

Features, each with the five standard files:

| Folder | What it does |
|---|---|
| `ithink_ndr_app/` | Failed deliveries: try again or return |
| `ithink_orders_app/` | Create, sync, list, count, track and cancel orders |
| `ithink_rates_app/` | Pincode check and rates by zone |
| `ithink_remittance_app/` | Cash-on-delivery payouts |
| `ithink_shipping_app/` | Labels, manifests, invoices |
| `ithink_store_app/` | Connected sales channels and their orders |
| `ithink_warehouse_app/` | States, cities, warehouses |

## src/logistics_app/

One layer over both partners. It has `route.py`, `controller.py`, `services.py` and `schemas.py`, but no `repository.py`, because it calls the partners through `providers/` instead.

| File | Purpose |
|---|---|
| `providers/base.py` | What every partner must provide |
| `providers/shiprocket_provider.py` | Shiprocket's quotes and booking |
| `providers/ithink_provider.py` | iThink's quotes and booking |

## src/inventory_app/

Books couriers for parcels that ScaleEzy Inventory sends over. It has the five standard files, plus:

| File | Purpose |
|---|---|
| `inventory_client.py` | Calls Inventory with a signed token |
| `signature.py` | Checks that an incoming parcel event really came from Inventory |
| `parcel_mapper.py` | Turns Inventory's parcel into a booking request |
| `partners.py` | Labels, pickups and tracking for each partner |
| `models.py` | Tables: shops, parcels, events, updates |
| `worker.py` | Background loop that resends, retries, settles unclear bookings and books parcels that waited |
| `booking.py` | Books a parcel safely: hold, attempt, answer, next partner, unknown |
| `booking_models.py`, `booking_repository.py` | Attempts, what booking knows about a parcel, the timeline |
| `parcel_actions.py` | What a shop sees of its parcels and can do with them |

## src/staff_app/

| File | Purpose |
|---|---|
| `services.py` | Signing in and out, too many tries, owners and staff, the first account |
| `passwords.py` | scrypt, temporary passwords, sign-in tokens |
| `models.py`, `schemas.py`, `route.py` | `staff_users` and `staff_sessions`, shapes, `/api/v1/auth/...` |

Every call passes `src/core/access_guard.py`, which accepts a key or a sign-in and decides what each may do.

## src/wallet_app/

| File | Purpose |
|---|---|
| `ledger.py` | The book. The only place wallet money moves |
| `services.py` | Recharges, corrections, refunds, return and weight charges |
| `rules.py` | Settings, margins and the price of a parcel |
| `cod.py` | Cash on delivery: expected, received, paid out |
| `balances.py` | Our own partner accounts, and the low-balance warnings |
| `nightly.py`, `worker.py` | The nightly check, and the loop that runs it |
| `issues.py` | What staff have to look at |
| `booking_words.py`, `money.py` | Reading a refusal; paise and rupees |
| `online.py`, `razorpay_client.py` | Online recharges through Razorpay: start, check, add once, take back |
| `controller.py`, `boutique_route.py`, `boutique_schemas.py` | A boutique's wallet and online recharges, as the CRM and the admin page call them |
| `models.py`, `schemas.py`, `route.py` | Tables, shapes, endpoints |

## resources/

| Path | Purpose |
|---|---|
| `csv/country-pin-code.csv` | Pincode data, 23 MB. Source for the SQLite file |
| `csv/country-pin-code.sqlite` | The same data in queryable form, 26 MB. **See problem 3** |
| `json/india-postal-by-pincode.json` | Extra India postal data, 4.4 MB |
| `csv/india-postal-lgd-mapping.csv` | Mentioned only in `docs/schema.md`. **See problem 5** |
| `json/india-district-index.json` | Mentioned only in `docs/schema.md`. **See problem 5** |
| `docs/LOGISTICS_PLAN.md` | The plan |
| `docs/adr/ADR-001-multi-provider-logistics-layer.md` | The design decision for multiple partners |
| `docs/schema.md` | Notes on the data files |
| `docs/Scaleezy-Logistic.postman_collection.json` | API requests for Postman |
| `tests/test_shiprocket_*.py` | Shiprocket features (9 files; the courier feature has none) |
| `tests/test_ithink_apis.py` | iThink |
| `tests/test_logistics_quotes.py`, `test_logistics_booking.py` | The partner layer |
| `tests/test_inventory_integration.py` | Inventory integration, offline |
| `tests/test_shipping_wallet.py` | The wallet, safe booking and online recharges: one test per case, offline |
| `tests/test_boutique_wallet.py` | The CRM's wallet calls and Razorpay, offline |
| `tests/test_real_connectors.py` | Booking through the real Shiprocket and iThink code; only the internet is faked |
| `tests/test_staff_login.py` | Signing in to the admin page: one test per case, offline |
| `tests/test_postal_code.py` | Pincode lookup |

## What is actually wrong

Most serious first.

1. **(Solved: API keys, a separate key for money, and a sign-in for people.) No sign-in on the API.** No route has any sign-in or permission check. The only protected route is the incoming Inventory events route, which checks a signature. `src/app.py` also allows requests from any website (`allow_origins=["*"]`). Anyone who can reach this server could book charged shipments, cancel orders and read the wallet balance. This is the urgent one if it is on the public internet.
2. **Item price is capped at ₹1.** `MAX_ITEM_PRICE = 1.0` in `src/config/order_config.py` is deliberate for testing, and `frontend/src/config/env_config.ts` has a matching limit. Both must be raised before real orders.
3. **Large data files in git.** The 23 MB CSV and the 26 MB SQLite file hold the same data, and the app can rebuild the SQLite from the CSV. Tracking both makes the repository heavier with every change.
4. **No database migrations.** `core/db.py` uses `create_all` at startup, which creates missing tables but does not change existing ones. Adding a column to a live table will not happen on its own. Alembic is not installed.
5. **Possibly unused data.** `india-postal-lgd-mapping.csv` and `india-district-index.json` are not used by the code, only described in `docs/schema.md`.
6. **Confusing names.** `core/db.py` and `core/database.py` are different things with nearly the same name.
7. **Thin layers.** Each feature has five files even when it does little. 23 of the 39 `controller.py` and `repository.py` files are under 25 lines. It is consistent, so this is a small cost.
8. **Tests are plain scripts.** They run one at a time with `python resources/tests/...`, and pytest is not used, so there is no single command to run them all. Some have `--live` modes, and `--live-write` creates real orders with the partner.
9. **Deployment lives outside the repo.** The live server (since 28 Dec 2026: our own, https://logistics-api.domsglobal.co) keeps its settings; the repo has only the `Dockerfile`.
10. **Adding a third partner touches two places.** It needs a new provider in `logistics_app/providers/` and changes in `inventory_app/partners.py`. This is fine at two partners and only worth revisiting at a third.

**Good news:**
- The layout is clean and consistent, and the README describes it.
- Imports run one way, with no circles between folders. `pincode_app` and `shiprocket_app` stand alone, and `logistics_app` and `inventory_app` sit on top of the partner folders. The one oddity is that `ithink_app` imports from `shiprocket_app`.
- `.env` and the `.pem` private keys are ignored by git and have never been committed.
