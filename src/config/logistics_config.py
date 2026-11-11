# Providers asked for quotes (all at the same time).
ENABLED_PROVIDERS = ["shiprocket", "ithink"]

# Time limit per provider for a quote. A slower provider is reported as "timeout"
# and the others are still returned (see ADR-001). 1.5 s covers a provider's first call after
# startup, which also opens the connection (iThink measured ~830 ms cold, ~200 ms warm).
QUOTE_TIMEOUT_SECONDS = 1.5

# After POST /logistics/shipments books a courier: time allowed for the Shiprocket pickup request
# and the label. The booking is answered either way; callers wait about a minute in total.
AFTER_BOOKING_TIMEOUT_SECONDS = 20.0
