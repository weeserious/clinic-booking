from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker
from app.errors import install_error_handlers
from app.routers import appointments, doctors, patients


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Clinic Booking API",
        version="1.0.0",
        description="Book, cancel and reschedule 30-minute appointments with the clinic's doctors.",
    )
    app.state.engine = make_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(app.state.engine)
    app.dependency_overrides[get_settings] = lambda: settings

    install_error_handlers(app)
    app.include_router(doctors.router)
    app.include_router(appointments.router)
    app.include_router(patients.router)

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    @app.get("/health", tags=["health"])
    def health(request: Request):
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": settings.version}

    return app


app = create_app()
