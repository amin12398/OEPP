from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import dashboard, devices, hierarchy, irrigation
from .config import settings
from .db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    client = None
    if settings.mqtt_host:
        # The API publishes valve commands (approvals, manual irrigation) directly.
        from .mqtt import connect_publisher

        client = connect_publisher(f"oepp-api-{os.getpid()}")
    yield
    if client is not None:
        client.loop_stop()
        client.disconnect()


app = FastAPI(
    title="Smart Irrigation Intelligence Platform",
    version="0.1.0",
    description="IoT monitoring, FAO-56 irrigation recommendations, anomaly detection and valve automation "
    "for greenhouse crops.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
for module in (hierarchy, devices, irrigation, dashboard):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "mqtt": bool(settings.mqtt_host)}
