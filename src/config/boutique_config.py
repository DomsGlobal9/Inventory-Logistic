# Boutiques' pickup addresses (src/boutique_app).

# Start of every pickup's name at the partners: "SCZ-12 Lakshmi Boutique" in Shiprocket,
# "Lakshmi Boutique (SCZ-12)" in iThink, so staff can tell whose it is in the partners' panels.
# 12 is the pickup's ID here, which says exactly which boutique and address it is.
PICKUP_NAME_PREFIX = "SCZ"

# How often the background loop asks iThink whether waiting warehouses are approved.
ITHINK_RECHECK_SECONDS = 15 * 60
