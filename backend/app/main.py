import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.db.seed import seed_database
from app.db.session import SessionLocal
from app.tasks.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _run_startup_seed() -> None:
    settings = get_settings()
    if not settings.seed_on_startup:
        return
    db = SessionLocal()
    try:
        stats = seed_database(db)
        logger.info("Seed completed: %s", stats)
        from app.analytics.pipeline import AnalyticsPipeline
        from app.models import PredictionResult

        if db.query(PredictionResult).count() == 0:
            logger.info("Running initial analytics pass...")
            AnalyticsPipeline(db).run()
    except Exception:
        logger.exception("Startup seed/analytics failed")
        db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Seed in background so /health becomes ready immediately (important on small hosts).
    threading.Thread(target=_run_startup_seed, name="startup-seed", daemon=True).start()
    try:
        start_scheduler()
    except Exception:
        logger.exception("Failed to start scheduler")
    yield
    stop_scheduler()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Веб-приложение мониторинга и предиктивной аналитики "
            "глубинно-насосного оборудования нефтяных скважин"
        ),
        lifespan=lifespan,
    )
    cors_origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if cors_origins == ["*"] else cors_origins,
        allow_credentials=cors_origins != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health")
    def health():
        return {"status": "ok", "app": settings.app_name}

    static_dir = Path(os.environ.get("STATIC_DIR", "/app/static"))
    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        def spa_fallback(full_path: str) -> FileResponse:
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
