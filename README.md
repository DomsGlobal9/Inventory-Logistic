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
│   │   └── shiprocket_config.py  # Shiprocket base URL, endpoint paths, token TTL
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
├── frontend/                  # Vite + TypeScript UI for the API (see "Frontend" below)
├── resources/                 # Everything that isn't app code
│   ├── csv/                   # Pincode datasets (+ generated SQLite)
│   ├── json/                  # LGD / district datasets
│   ├── docs/                  # Dataset schema docs, Postman collection
│   └── tests/                 # Test scripts
├── requirements.txt
└── README.md
```

To add a new feature (e.g. `shipments`, `tracking`), create `src/<name>_app/` with `route.py`, `controller.py`, `services.py` (plus `repository.py` / `models.py` / `schemas.py` if it needs them) and include its router in `src/main_router.py`.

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
