import os

from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine

metadata = MetaData()


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.getenv("PEP45_DATABASE_URL", "sqlite:///./pep.sqlite3")
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)
