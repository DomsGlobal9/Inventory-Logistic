from pathlib import Path
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RESOURCES_DIR = PROJECT_ROOT / "resources"


def _find_env_file() -> str:
    cur = Path(__file__).resolve().parent
    while cur != cur.parent:
        candidate = cur / ".env"
        if candidate.exists():
            return str(candidate)
        cur = cur.parent
    return ".env"


class Settings(BaseSettings):
    EXTERNAL_BASE_URL: str = "https://api.postalpincode.in/pincode"

    # Shiprocket (values come from .env)
    SHIPROCKET_BASE_URL: str = "https://apiv2.shiprocket.in/v1/external"
    USEREMAIL: str = ""
    USERPASSWORD: SecretStr = SecretStr("")

    # iThink Logistics (values come from .env). Staging: https://pre-alpha.ithinklogistics.com/api_v3
    ITHINK_BASE_URL: str = "https://my.ithinklogistics.com/api_v3"
    ITHINK_ACCESS_TOKEN: SecretStr = SecretStr("")
    ITHINK_SECRET_KEY: SecretStr = SecretStr("")

    # ScaleEzy Inventory (values come from .env). See src/config/inventory_config.py.
    INVENTORY_BASE_URL: str = "https://inventory-backend-1-ym8d.onrender.com/api/v1/internal/modules/logistics"
    INVENTORY_JWT_ISSUER: str = "scaleezy-logistics"
    INVENTORY_JWT_KEY_ID: str = ""
    INVENTORY_JWT_SUBJECT: str = "logistics-backend"
    INVENTORY_JWT_AUDIENCE: str = "inventory"
    INVENTORY_JWT_PRIVATE_KEY: SecretStr = SecretStr("")
    INVENTORY_JWT_TTL_SECONDS: int = 300
    INVENTORY_TIMEOUT_SECONDS: float = 5.0
    # Shared secret Inventory signs parcel events with (their LOGISTICS_EVENTS_SECRET).
    INVENTORY_EVENTS_SECRET: SecretStr = SecretStr("")

    # Razorpay: shops and boutiques recharge their shipping wallet (src/wallet_app), with ScaleEzy's own
    # account. RAZORPAY_ENVIRONMENT (test / live) says which pair is used.
    RAZORPAY_ENVIRONMENT: str = "test"
    RAZORPAY_TEST_KEY_ID: str = ""
    RAZORPAY_TEST_KEY_SECRET: SecretStr = SecretStr("")
    RAZORPAY_PROD_KEY_ID: str = ""
    RAZORPAY_PROD_KEY_SECRET: SecretStr = SecretStr("")
    # The live server refuses test mode (test money would pay for real parcels), unless this is true.
    RAZORPAY_ALLOW_TEST_RECHARGES: bool = False
    # From the webhook set up in Razorpay's dashboard. Empty = the webhook is off; payments are
    # then credited when Checkout reports back, or by the background check.
    RAZORPAY_WEBHOOK_SECRET: SecretStr = SecretStr("")

    # "on": a shop's store and a boutique's pickup address are registered with the courier partners by themselves
    # (src/store_app). Off unless set, so an ordinary deploy never registers anything on the real accounts.
    STORE_REGISTRATION: str = ""

    # Our own database (shops, parcels, events, updates). postgresql://... in production;
    # empty = a local SQLite file under resources/ (development only).
    DATABASE_URL: str = ""

    # API access (src/core/access_guard.py, src/config/security_config.py).
    # Keys callers send in X-API-Key, comma-separated so a key can be rotated without
    # downtime. Each at least 32 characters. Empty = no check, which is refused in
    # production (ENVIRONMENT=production, or running on Render).
    LOGISTICS_API_KEYS: SecretStr = SecretStr("")
    # Keys that may also use /staff/money/... (they add and take wallet money). Give one to the
    # Platform Console's server only. Empty = those calls are refused wherever keys are required.
    LOGISTICS_MONEY_KEYS: SecretStr = SecretStr("")
    # The first person who may sign in to the admin page (src/staff_app). They choose their own password at
    # the first sign-in. Changing STAFF_FIRST_PASSWORD later resets that account: the way back in.
    STAFF_FIRST_EMAIL: str = ""
    STAFF_FIRST_PASSWORD: SecretStr = SecretStr("")
    ENVIRONMENT: str = ""
    # Browser origins allowed to call the API (the admin screen). Comma-separated.
    CORS_ORIGINS: str = "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:5175,http://localhost:5175"
    # Requests per minute. Charged calls (booking) have their own, much lower limit.
    # Inventory's server calls for every shop with one key: these fit many shops at once.
    RATE_LIMIT_PER_MINUTE: int = 1200
    BOOKING_RATE_LIMIT_PER_MINUTE: int = 60
    EVENTS_RATE_LIMIT_PER_MINUTE: int = 300
    AUTH_FAILURE_LIMIT_PER_MINUTE: int = 20

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
EXTERNAL_BASE_URL = settings.EXTERNAL_BASE_URL
