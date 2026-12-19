import os
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import get_clock
from app.main import create_app
from app.models import Base
from app.seed import seed

NAIROBI = ZoneInfo("Africa/Nairobi")
NOW = datetime(2027, 1, 4, 7, 0, tzinfo=NAIROBI)


def at(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2027, 1, day, hour, minute, tzinfo=NAIROBI).isoformat()


class Clock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now.astimezone(UTC)


@pytest.fixture
def settings(tmp_path) -> Settings:
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    return Settings(database_url=url, timezone="Africa/Nairobi", slot_minutes=30, min_lead_minutes=60)


@pytest.fixture
def app(settings):
    application = create_app(settings)
    engine = application.state.engine
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
    yield application
    engine.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock(NOW)


@pytest.fixture
def client(app, clock) -> TestClient:
    app.dependency_overrides[get_clock] = lambda: clock
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def book(client):
    def _book(doctor_id=1, patient_id=1, start_at=None, **extra):
        payload = {"doctor_id": doctor_id, "patient_id": patient_id, "start_at": start_at or at(4, 9), **extra}
        return client.post("/appointments", json=payload)

    return _book
