from src.config.env_config import settings

# ScaleEzy Inventory: the product and order server that sends us packed parcels
# (POST /api/v1/inventory/events) and receives our booking and status updates.
INVENTORY_BASE_URL = settings.INVENTORY_BASE_URL.rstrip("/")

# Signed service token (RS256) on every call to Inventory.
INVENTORY_JWT_SCOPE = ["modules:logistics"]
INVENTORY_JWT_TTL_SECONDS = settings.INVENTORY_JWT_TTL_SECONDS
# Mint a fresh token this long before the current one expires.
INVENTORY_JWT_REFRESH_MARGIN_SECONDS = 30

INVENTORY_TIMEOUT_SECONDS = settings.INVENTORY_TIMEOUT_SECONDS
INVENTORY_CONNECT_TIMEOUT_SECONDS = 5.0

# Parcel events: how far x-inventory-timestamp may be from our clock. Generous, because
# Inventory retries a batch up to 12 times with growing gaps.
INVENTORY_EVENTS_MAX_SKEW_SECONDS = 15 * 60

# Our status updates to Inventory are kept in an outbox and retried with growing gaps.
UPDATE_RETRY_BASE_SECONDS = 30
UPDATE_RETRY_MAX_SECONDS = 60 * 60
UPDATE_MAX_ATTEMPTS = 12

# The background worker: how often it retries updates / books waiting parcels, and how
# often it asks the partners where booked parcels are.
WORKER_INTERVAL_SECONDS = 30
TRACKING_SYNC_SECONDS = 30 * 60
TRACKING_MAX_BATCHES = 100  # of 50 parcels, in one round

# Inventory accepts at most this many SKUs per products call.
MAX_SKUS_PER_CALL = 50
# A shop's whole product list comes 1 to 100 a page (their note, section 2.2a).
MAX_PRODUCTS_PER_PAGE = 100

# Label size asked from iThink (4x6 thermal labels are A6).
ITHINK_LABEL_PAGE_SIZE = "A6"


class InventoryEndpoints:
    """Inventory paths, relative to INVENTORY_BASE_URL."""

    SHOP = "/shops/{client_id}"
    PRODUCT = "/shops/{client_id}/products/{sku}"
    PRODUCTS = "/shops/{client_id}/products"
    PRODUCT_SEARCH = "/shops/{client_id}/products/search"
    PARCEL_UPDATES = "/shops/{client_id}/parcels/{parcel_id}/updates"
