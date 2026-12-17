from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .db import init_db

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="DependenX API",
    description="Intelligent microservice change-impact analysis",
    version="1.0.0",
)

origins = {"http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173", *config.EXTRA_CORS}
if config.FRONTEND_URL:
    origins.add(config.FRONTEND_URL)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(origins),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/api/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "service": "dependenx-api", "version": app.version}


# Routers are registered at the bottom so a broken router never hides /api/health.
from .routes import analysis, history, reports, repository  # noqa: E402

app.include_router(repository.router)
app.include_router(analysis.router)
app.include_router(reports.router)
app.include_router(history.router)
