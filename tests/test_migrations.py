import os

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext

from app import config as app_config
from app.db import make_engine
from app.models import Base


@pytest.fixture
def migrated_url(tmp_path, monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'migrate.db'}"
    engine = make_engine(url)
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    engine.dispose()
    monkeypatch.setenv("CLINIC_DATABASE_URL", url)
    app_config.get_settings.cache_clear()
    yield url
    app_config.get_settings.cache_clear()


def test_migrations_match_models_and_downgrade(migrated_url):
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    engine = make_engine(migrated_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
    command.downgrade(cfg, "base")
    engine.dispose()
