from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.adapters.database import build_engine
from src.adapters.profiles import ProfileRepository
from src.api.adaptations import router as adaptations_router
from src.api.profiles import router as profiles_router


def create_app(database_url: str | None = None) -> FastAPI:
    engine = build_engine(database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="PEP45", lifespan=lifespan)
    app.state.profiles = ProfileRepository(engine)
    app.include_router(profiles_router)
    app.include_router(adaptations_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
