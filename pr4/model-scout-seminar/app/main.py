"""Точка входа: uv run fastapi dev. Документация API: http://127.0.0.1:8000/docs"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.routes import arena, health, leaderboard, models, runs, speed, suites, twist
from app.clients.hf import HubClient
from app.clients.llm import LLMClient
from app.config import Settings
from app.services.arena import Arena
from app.services.registry import load_registry
from app.storage import RunStore


@asynccontextmanager
async def lifespan(app: FastAPI):
    # всё тяжёлое создаём один раз при старте, маршруты берут это через Depends
    settings = app.state.settings
    app.state.registry = load_registry(settings.models_file)
    app.state.store = RunStore(settings.runs_dir)
    app.state.llm = LLMClient(app.state.registry, settings)
    app.state.hub = HubClient(settings.hf_token)
    app.state.arena = Arena(settings.runs_dir / "votes.jsonl")
    try:
        yield
    finally:
        await app.state.llm.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)   # одна строка на вызов — наша, не их
    app = FastAPI(title="model-scout", version=__version__, lifespan=lifespan,
                  description="Свой лидерборд за 90 минут: замеры, подвох, арена.")
    app.state.settings = settings
    app.include_router(health.router)
    for module in (models, suites, runs, leaderboard, twist, arena, speed):
        app.include_router(module.router, prefix="/v1")
    static = Path(__file__).resolve().parent / "static"
    app.mount("/assets", StaticFiles(directory=static), name="assets")

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/ui")

    @app.get("/ui", include_in_schema=False)
    def ui():
        return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
