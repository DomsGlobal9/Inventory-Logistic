import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.main_router import main_router
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.ithink_app.ithink_client import ithink_http
from src.pincode_app.services import postal_code_service
from src.core.db import close_engine, create_tables
from src.inventory_app.inventory_client import inventory_http
from src.inventory_app.worker import inventory_worker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The Inventory integration needs its tables. If the database is unreachable the rest of the
    # API still starts; only /api/v1/inventory/... fails until it is fixed.
    try:
        await create_tables()
        inventory_worker.start()
    except Exception as exc:
        # A wrong DATABASE_URL is a setup mistake, not a crash: say what to fix in one line.
        logger.error(
            "Database not reachable (%s: %s). The Inventory integration is off. Fix DATABASE_URL in .env "
            "(a real postgresql://… address, or leave it empty for the local SQLite file) and restart.",
            exc.__class__.__name__, exc)
        logger.debug("Database connection error", exc_info=True)
    yield
    await inventory_worker.stop()
    await inventory_http.close()
    await close_engine()
    await postal_code_service.close()
    await shiprocket_http.close()
    await ithink_http.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Scaleezy Logistics API",
        description="Asynchronous logistics and multi-carrier management service for Scaleezy Boutique CRM",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(main_router)

    @app.get("/")
    async def root():
        return {
            "status": "ok",
            "service": "Scaleezy Logistics Backend",
            "version": "1.0.0",
            "docs_url": "/docs",
        }

    return app
