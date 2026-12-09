import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from src.api.main import create_app


@pytest.fixture(scope="session")
def database_url(tmp_path_factory):
    sqlite_path = tmp_path_factory.mktemp("db") / "profiles.sqlite3"
    url = os.environ.get("PEP45_TEST_DATABASE_URL", f"sqlite:///{sqlite_path}")
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return url


@pytest.fixture
def client(database_url):
    with TestClient(create_app(database_url=database_url)) as test_client:
        yield test_client


@pytest.fixture
def profile_settings():
    return {
        "name": "Profil synthétique",
        "font": "Luciole",
        "font_size": 22,
        "bold": True,
        "line_spacing": 1.5,
    }
