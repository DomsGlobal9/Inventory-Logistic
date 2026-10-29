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

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
EXTERNAL_BASE_URL = settings.EXTERNAL_BASE_URL
