from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.routers.postal_code_router import router as postal_code_router
from src.services.postal_code_service import postal_code_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await postal_code_service.close()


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

app.include_router(postal_code_router)


@app.get("/")
async def root():
    return {
        "status": "ok",
        "service": "Scaleezy Logistics Backend",
        "version": "1.0.0",
        "docs_url": "/docs",
    }
