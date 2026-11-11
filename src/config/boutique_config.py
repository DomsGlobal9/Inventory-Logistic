# Boutiques' pickup addresses (src/boutique_app).

# Start of every pickup's name at the partners: "SCZ-12 Lakshmi Boutique" in Shiprocket,
# "Lakshmi Boutique (SCZ-12)" in iThink, so staff can tell whose it is in the partners' panels.
# 12 is the pickup's ID here, which says exactly which boutique and address it is.
PICKUP_NAME_PREFIX = "SCZ"

# How often the background loop asks iThink whether waiting warehouses are approved.
ITHINK_RECHECK_SECONDS = 15 * 60

# How long a courier option (quote_id) can be booked after it was shown. Partners' prices move.
QUOTE_TTL_SECONDS = 30 * 60

# A booking whose answer never came is only called "not made" once the partner has had this
# long to show it: a search straight after can miss an order just made.
NOT_FOUND_GRACE_SECONDS = 2 * 60

# Labels are passed through to the CRM (so no partner link reaches a boutique): at most this big.
LABEL_MAX_BYTES = 10 * 1024 * 1024
