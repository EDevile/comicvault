"""FastAPI application factory (also used for the headless server mode)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import router
from .registry import Registry
from .users import UserManager

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"


def create_app(config_path: Path | None = None, headless: bool = False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(instance: FastAPI) -> AsyncIterator[None]:
        yield
        instance.state.registry.shutdown()
        instance.state.users.close()

    app = FastAPI(title="ComicVault", version=__version__, lifespan=lifespan)
    app.state.registry = Registry(config_path)
    app.state.users = UserManager(app.state.registry.config_path.parent / "users.db")
    app.state.headless = headless
    app.state.version = __version__
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/webui")

    if WEB_ROOT.is_dir():
        app.mount("/webui", StaticFiles(directory=WEB_ROOT, html=True), name="webui")
    return app
