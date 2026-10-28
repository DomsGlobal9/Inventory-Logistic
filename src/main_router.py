from fastapi import APIRouter
from src.pincode_app.route import router as pincode_router
from src.shiprocket_auth_app.route import router as shiprocket_auth_router

# Main router: common connection point for every feature router, mounted under /api/v1.
# To add a feature (e.g. shipments, orders, tracking), create src/<name>_app/
# with route/controller/services (+ repository/models/schemas if needed) and include its router below.
main_router = APIRouter(prefix="/api/v1")

main_router.include_router(pincode_router)
main_router.include_router(shiprocket_auth_router)
