"""Точка входа: создание приложения FastAPI."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import config
from .api import router, websocket_endpoint


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="CT-Flow: мессенджер и таск-трекер", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    app.add_api_websocket_route("/ws", websocket_endpoint)
    if os.path.isdir(config.FRONTEND_DIR):
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
