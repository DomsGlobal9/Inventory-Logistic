from fastapi import APIRouter
from src.shiprocket_app.shiprocket_auth_app.route import router as shiprocket_auth_router
from src.shiprocket_app.shiprocket_pickup_app.route import router as shiprocket_pickup_router
from src.shiprocket_app.shiprocket_serviceability_app.route import router as shiprocket_serviceability_router
from src.shiprocket_app.shiprocket_orders_app.route import router as shiprocket_orders_router

# Shiprocket router: common connection point for every shiprocket_<topic>_app, mounted under /shiprocket.
# To add a topic (e.g. pickup, orders, tracking), create src/shiprocket_app/shiprocket_<topic>_app/
# with route/controller/services (+ repository/models/schemas if needed) and include its router below.
shiprocket_router = APIRouter(prefix="/shiprocket")

shiprocket_router.include_router(shiprocket_auth_router)
shiprocket_router.include_router(shiprocket_pickup_router)
shiprocket_router.include_router(shiprocket_serviceability_router)
shiprocket_router.include_router(shiprocket_orders_router)
