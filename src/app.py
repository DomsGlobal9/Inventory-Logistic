from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routes import api_router
from app.modules.postal_code.service import postal_code_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await postal_code_service.close()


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

    app.include_router(api_router)

    @app.get("/")
    async def root():
        return {
            "status": "ok",
            "service": "Scaleezy Logistics Backend",
            "version": "1.0.0",
            "docs_url": "/docs",
        }

    return app
