from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.api import health, config, runs, artifacts, phase1, phase2, phase3
from app.core.services import init_services, cleanup_services

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_services()
    yield
    # Shutdown
    await cleanup_services()

app = FastAPI(
    title="Engine3 Backend",
    version="0.1.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3100", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["health"])
app.include_router(config.router, prefix="/config", tags=["config"])
app.include_router(runs.router, prefix="/runs", tags=["runs"])
app.include_router(artifacts.router, prefix="/artifacts", tags=["artifacts"])
app.include_router(phase1.router, prefix="/api", tags=["phase1"])
app.include_router(phase2.router, prefix="/api", tags=["phase2"])
app.include_router(phase3.router, prefix="/api", tags=["phase3"])

@app.get("/")
async def root():
    return {
        "message": "Engine3 Backend API",
        "version": "0.1.0",
        "docs": "/docs"
    }
