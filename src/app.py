import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from src.config.security_config import API_KEY_HEADER, PROTECTED_PREFIX, SIGNED_PATHS, security_config
from src.core.access_guard import AccessGuard
from src.main_router import main_router
from src.shiprocket_app.shiprocket_client import shiprocket_http
from src.ithink_app.ithink_client import ithink_http
from src.pincode_app.services import postal_code_service
from src.core.db import close_engine, create_tables
from src.inventory_app.inventory_client import inventory_http
from src.inventory_app.worker import inventory_worker
from src.boutique_app.worker import pickup_worker
from src.staff_app.services import staff_service
from src.wallet_app.razorpay_client import razorpay_client
from src.wallet_app.worker import money_worker

logger = logging.getLogger(__name__)

ADMIN_PAGE = Path(__file__).resolve().parent / "admin_page" / "site"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The Inventory integration and boutiques' pickups need their tables. If the database is
    # unreachable the rest of the API still starts; only /inventory/... and /boutiques/...,
    # /staff/... fail until it is fixed.
    try:
        await create_tables()
        await staff_service.first_owner()
        inventory_worker.start()
        pickup_worker.start()
        money_worker.start()
    except Exception as exc:
        # A wrong DATABASE_URL is a setup mistake, not a crash: say what to fix in one line.
        logger.error(
            "Database not reachable (%s: %s). The Inventory integration is off. Fix DATABASE_URL in .env "
            "(a real postgresql://… address, or leave it empty for the local SQLite file) and restart.",
            exc.__class__.__name__, exc)
        logger.debug("Database connection error", exc_info=True)
    yield
    await money_worker.stop()
    await pickup_worker.stop()
    await inventory_worker.stop()
    await inventory_http.close()
    await close_engine()
    await postal_code_service.close()
    await shiprocket_http.close()
    await ithink_http.close()
    await razorpay_client.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Scaleezy Logistics API",
        description="Asynchronous logistics and multi-carrier management service for Scaleezy Boutique CRM",
        version="1.0.0",
        lifespan=lifespan,
    )

    # The guard (API key + rate limits) sits inside CORS, so its 401 / 429 answers still carry
    # CORS headers and the admin screen can read them. Server-to-server callers (the CRM) are
    # not affected by CORS at all; only the listed browser origins may call from a page.
    app.add_middleware(AccessGuard)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=security_config.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", API_KEY_HEADER],
        expose_headers=["Retry-After"],
    )

    app.include_router(main_router)
    # The staff admin page (frontend/, built with `npm run build:admin`), from this same server: /admin.
    if ADMIN_PAGE.is_dir():
        app.mount("/admin", StaticFiles(directory=ADMIN_PAGE, html=True), name="admin")
    _document_api_key(app)

    @app.head("/", include_in_schema=False)  # how Render asks whether we are up
    @app.get("/")
    async def root():
        return {
            "status": "ok",
            "service": "Scaleezy Logistics Backend",
            "version": "1.0.0",
            "docs_url": "/docs",
        }

    return app


def _document_api_key(app: FastAPI) -> None:
    """Show the key in the OpenAPI schema, so /docs has an Authorize button that sends it."""

    def schema():
        if app.openapi_schema:
            return app.openapi_schema
        spec = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        spec.setdefault("components", {}).setdefault("securitySchemes", {})["ApiKey"] = {
            "type": "apiKey", "in": "header", "name": API_KEY_HEADER,
            "description": "One of the keys in LOGISTICS_API_KEYS.",
        }
        for path, operations in spec.get("paths", {}).items():
            if not path.startswith(PROTECTED_PREFIX) or path.rstrip("/") in SIGNED_PATHS:
                continue
            for operation in operations.values():
                operation["security"] = [{"ApiKey": []}]
        app.openapi_schema = spec
        return spec

    app.openapi = schema
