from src.logistics_app.providers.ithink_provider import IThinkProvider
from src.logistics_app.providers.shiprocket_provider import ShiprocketProvider

# All available connectors, by code. src/config/logistics_config.py decides which are enabled.
PROVIDERS = {"shiprocket": ShiprocketProvider(), "ithink": IThinkProvider()}

__all__ = ["PROVIDERS"]
