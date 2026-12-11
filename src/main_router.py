from fastapi import APIRouter
from src.pincode_app.route import router as pincode_router
from src.shiprocket_app.shiprocket_router import shiprocket_router
from src.ithink_app.ithink_router import ithink_router
from src.logistics_app.route import router as logistics_router
from src.inventory_app.route import router as inventory_router
from src.boutique_app.route import router as boutique_router
from src.boutique_app.shipment_route import router as boutique_shipment_router
from src.wallet_app.route import router as wallet_router
from src.wallet_app.boutique_route import router as boutique_wallet_router
from src.store_app.route import router as store_router
from src.staff_app.route import router as staff_router

# Main router: common connection point for every feature router, mounted under /api/v1.
# To add a feature (e.g. shipments, orders, tracking), create src/<name>_app/
# with route/controller/services (+ repository/models/schemas if needed) and include its router below.
main_router = APIRouter(prefix="/api/v1")

main_router.include_router(pincode_router)
main_router.include_router(shiprocket_router)
main_router.include_router(ithink_router)
main_router.include_router(logistics_router)
main_router.include_router(inventory_router)
main_router.include_router(boutique_router)
main_router.include_router(boutique_shipment_router)
main_router.include_router(boutique_wallet_router)
main_router.include_router(wallet_router)
main_router.include_router(store_router)
main_router.include_router(staff_router)
