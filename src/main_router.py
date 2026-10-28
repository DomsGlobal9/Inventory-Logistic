from fastapi import APIRouter
from app.modules.postal_code.route import router as postal_code_router

# Main router: every module's router is mounted here under /api/v1.
# To add a module (e.g. shipments, orders, tracking), create app/modules/<name>/
# with route/controller/service/repository/models and include its router below.
api_router = APIRouter(prefix="/api/v1")

api_router.include_router(postal_code_router)
