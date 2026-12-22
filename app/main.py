from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker
from app.errors import install_error_handlers
from app.routers import appointments, doctors, patients
from app.web import reference
from app.web import routes as web


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Clinic Booking API",
        version="1.0.0",
        description="Book, cancel and reschedule 30-minute appointments with the clinic's doctors.",
        docs_url=None,
        redoc_url=None,
    )
    app.state.engine = make_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(app.state.engine)
    app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="clinic_session",
        max_age=60 * 60 * 24 * 30,
        same_site="lax",
        https_only=settings.secure_cookies,
    )
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "web" / "static"), name="static")

    install_error_handlers(app)
    app.include_router(doctors.router)
    app.include_router(appointments.router)
    app.include_router(patients.router)
    app.include_router(web.router)
    app.include_router(reference.router)

    @app.get("/health", tags=["health"])
    def health(request: Request):
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": settings.version}

    return app


app = create_app()
