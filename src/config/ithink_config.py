from src.config.env_config import settings

ITHINK_BASE_URL = settings.ITHINK_BASE_URL.rstrip("/")
# Tracking lives on a separate production host (api.ithinklogistics.com); staging uses the same host for everything.
ITHINK_TRACK_BASE_URL = ITHINK_BASE_URL.replace("://my.ithinklogistics.com", "://api.ithinklogistics.com")

ITHINK_TIMEOUT_SECONDS = 30.0
ITHINK_CONNECT_TIMEOUT_SECONDS = 10.0

INDIA_COUNTRY_ID = 101


class IThinkEndpoints:
    """iThink Logistics API v3 paths, relative to ITHINK_BASE_URL. Every call is a POST with {"data": {...}}."""

    # Pincode & rates
    PINCODE_CHECK = "/pincode/check.json"
    RATE_CHECK = "/rate/check.json"
    RATE_ZONE = "/rate/zone_rate.json"
    # Warehouse (pickup / return addresses) and locations
    STATES = "/state/get.json"
    CITIES = "/city/get.json"
    WAREHOUSE_ADD = "/warehouse/add.json"
    WAREHOUSE_GET = "/warehouse/get.json"
    # Orders
    ORDER_ADD = "/order/add.json"  # books a courier + AWB immediately (charged)
    ORDER_SYNC = "/order/sync.json"  # pushes the order to the panel without a courier
    ORDER_DETAILS = "/order/get_details.json"
    ORDER_COUNT = "/order/get_details_count.json"
    ORDER_AWBS = "/order/get_awb.json"
    ORDER_CANCEL = "/order/cancel.json"
    ORDER_UPDATE_PAYMENT = "/order/update-payment.json"
    ORDER_TRACK = "/order/track.json"  # on ITHINK_TRACK_BASE_URL
    # Shipping documents
    LABEL = "/shipping/label.json"
    MANIFEST = "/shipping/manifest.json"
    INVOICE = "/shipping/invoice.json"
    # Remittance (COD payouts)
    REMITTANCE = "/remittance/get.json"
    REMITTANCE_DETAILS = "/remittance/get_details.json"
    # Stores (connected sales channels)
    STORES = "/store/get.json"
    STORE_ORDER_LIST = "/store/get-order-list.json"
    STORE_ORDER_DETAILS = "/store/get-order-details.json"
    # NDR (failed deliveries)
    NDR_ACTION = "/ndr/add-reattempt-rto.json"
