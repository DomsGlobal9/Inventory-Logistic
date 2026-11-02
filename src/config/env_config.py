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

    # Our own database (shops, parcels, events, updates). postgresql://... in production;
    # empty = a local SQLite file under resources/ (development only).
    DATABASE_URL: str = ""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
EXTERNAL_BASE_URL = settings.EXTERNAL_BASE_URL
