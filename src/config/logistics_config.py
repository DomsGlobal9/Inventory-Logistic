# Providers asked for quotes (all at the same time).
ENABLED_PROVIDERS = ["shiprocket", "ithink"]

# Time limit per provider for a quote. A slower provider is reported as "timeout"
# and the others are still returned (see ADR-001). 1.5 s covers a provider's first call after
# startup, which also opens the connection (iThink measured ~830 ms cold, ~200 ms warm).
QUOTE_TIMEOUT_SECONDS = 1.5
