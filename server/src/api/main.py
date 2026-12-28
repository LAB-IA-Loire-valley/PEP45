from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from src.adapters.reading.fonts import list_fonts
from src.adapters.storage.database import build_engine
from src.adapters.storage.job_files import JobFiles
from src.adapters.storage.jobs import JobQueue
from src.adapters.storage.profiles import ProfileRepository
from src.api.adaptations import router as adaptations_router
from src.api.conversions import router as conversions_router
from src.api.jobs import router as jobs_router
from src.api.profiles import router as profiles_router


def create_app(
    database_url: str | None = None, *, storage_dir: Path | None = None
) -> FastAPI:
    engine = build_engine(database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="PEP45", lifespan=lifespan)
    app.state.profiles = ProfileRepository(engine)
    app.state.jobs = JobQueue(engine)
    app.state.job_files = JobFiles(storage_dir)
    app.include_router(profiles_router)
    app.include_router(adaptations_router)
    app.include_router(conversions_router)
    app.include_router(jobs_router)

    @app.get("/fonts")
    def fonts():
        return list_fonts()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
