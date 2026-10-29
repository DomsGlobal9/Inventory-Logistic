from fastapi import APIRouter
from src.ithink_app.ithink_warehouse_app.route import router as ithink_warehouse_router
from src.ithink_app.ithink_rates_app.route import router as ithink_rates_router
from src.ithink_app.ithink_orders_app.route import router as ithink_orders_router
from src.ithink_app.ithink_shipping_app.route import router as ithink_shipping_router
from src.ithink_app.ithink_ndr_app.route import router as ithink_ndr_router
from src.ithink_app.ithink_remittance_app.route import router as ithink_remittance_router
from src.ithink_app.ithink_store_app.route import router as ithink_store_router

# iThink router: common connection point for every ithink_<topic>_app, mounted under /ithink.
# To add a topic, create src/ithink_app/ithink_<topic>_app/ with route/controller/services (+ repository/schemas)
# and include its router below.
ithink_router = APIRouter(prefix="/ithink")

ithink_router.include_router(ithink_warehouse_router)
ithink_router.include_router(ithink_rates_router)
ithink_router.include_router(ithink_orders_router)
ithink_router.include_router(ithink_shipping_router)
ithink_router.include_router(ithink_ndr_router)
ithink_router.include_router(ithink_remittance_router)
ithink_router.include_router(ithink_store_router)
