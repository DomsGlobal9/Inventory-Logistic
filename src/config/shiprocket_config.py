from src.config.env_config import settings

SHIPROCKET_BASE_URL = settings.SHIPROCKET_BASE_URL.rstrip("/")

# Shiprocket tokens are valid for 10 days; refresh one day early.
SHIPROCKET_TOKEN_TTL_HOURS = 240
SHIPROCKET_TOKEN_REFRESH_MARGIN_HOURS = 24

SHIPROCKET_TIMEOUT_SECONDS = 30.0
SHIPROCKET_CONNECT_TIMEOUT_SECONDS = 10.0
# Shiprocket refused our email and password: not tried again by itself for this long, so that quotes and
# the balance check cannot get the account locked. A new password means a restart, which tries at once.
SHIPROCKET_REFUSED_LOGIN_WAIT_SECONDS = 6 * 60 * 60


class ShiprocketEndpoints:
    """Shiprocket API paths, relative to SHIPROCKET_BASE_URL."""

    # Authentication
    AUTH_LOGIN = "/auth/login"
    AUTH_LOGOUT = "/auth/logout"

    # Pickup addresses
    PICKUP_LOCATIONS = "/settings/company/pickup"
    ADD_PICKUP_LOCATION = "/settings/company/addpickup"

    # Courier serviceability & rates
    COURIER_SERVICEABILITY = "/courier/serviceability/"
    ASSIGN_AWB = "/courier/assign/awb"  # books the courier: charged to the Shiprocket wallet
    GENERATE_PICKUP = "/courier/generate/pickup"  # asks the courier to collect booked shipments (free)
    GENERATE_LABEL = "/courier/generate/label"  # label PDF for booked shipments (free)
    TRACK_AWB = "/courier/track/awb/{awb}"

    # NDR (failed deliveries)
    NDR_ACTION = "/ndr/{awb}/action"

    # Orders
    CREATE_CUSTOM_ORDER = "/orders/create/adhoc"
    UPDATE_ORDER = "/orders/update/adhoc"
    CANCEL_ORDER = "/orders/cancel"
    UPDATE_ORDER_PICKUP_LOCATION = "/orders/address/pickup"
    UPDATE_DELIVERY_ADDRESS = "/orders/address/update"
    ORDERS = "/orders"
    ORDER_DETAILS = "/orders/show/{order_id}"
    EXPORT_ORDERS = "/orders/export"

    # Returns
    CREATE_RETURN_ORDER = "/orders/create/return"
    RETURN_ORDERS = "/orders/processing/return"

    # Shipments
    SHIPMENTS = "/shipments"
    SHIPMENT_DETAILS = "/shipments/{shipment_id}"

    # Products & inventory
    PRODUCTS = "/products"
    PRODUCT_DETAILS = "/products/show/{product_id}"
    INVENTORY = "/inventory"

    # Countries & locality
    COUNTRIES = "/countries"
    COUNTRY_ZONES = "/countries/show/{country_id}"
    POSTCODE_DETAILS = "/open/postcode/details"

    # Account & billing
    WALLET_BALANCE = "/account/details/wallet-balance"
    ACCOUNT_STATEMENT = "/account/details/statement"
    BILLING_DISCREPANCY = "/billing/discrepancy"


def shiprocket_url(path: str, **path_params: str) -> str:
    """Build a full Shiprocket URL, e.g. shiprocket_url(ShiprocketEndpoints.ORDER_DETAILS, order_id="123")."""
    return f"{SHIPROCKET_BASE_URL}{path.format(**path_params)}"
