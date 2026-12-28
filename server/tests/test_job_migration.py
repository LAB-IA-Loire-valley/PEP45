from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import JSON, bindparam, text

from src.adapters.storage.database import build_engine
from src.adapters.storage.jobs import JobQueue
from src.adapters.storage.profiles import ProfileRepository
from src.domain.jobs import SourceFormat
from src.domain.profiles import Profile


def test_migration_preserves_existing_docx_jobs(tmp_path, profile_settings):
    database_url = f"sqlite:///{tmp_path / 'old.sqlite3'}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = database_url
    command.upgrade(config, "0002_adaptation_jobs")
    engine = build_engine(database_url)
    profile = Profile(id=uuid4(), **profile_settings)
    job_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO profiles (id, name, font, font_size, bold, line_spacing) "
                "VALUES (:id, :name, :font, :font_size, :bold, :line_spacing)"
            ),
            {"id": profile.id.hex, **profile_settings},
        )
        connection.execute(
            text(
                "INSERT INTO adaptation_jobs "
                "(id, profile_snapshot, status, created_at, attempts) "
                "VALUES (:id, :profile, 'queued', 100, 0)"
            ).bindparams(bindparam("profile", type_=JSON)),
            {
                "id": job_id.hex,
                "profile": profile.model_dump(mode="json", exclude_unset=True),
            },
        )

    command.upgrade(config, "head")
    job = JobQueue(engine).claim(now=101, lease_seconds=10)
    assert job is not None
    assert job.id == job_id
    assert job.source_format is SourceFormat.DOCX
    assert job.profile == profile
    assert ProfileRepository(engine).get(profile.id) == profile
    engine.dispose()


def test_upgrade_from_reading_aids_includes_custom_fonts(tmp_path):
    config = Config("alembic.ini")
    url = f"sqlite:///{tmp_path / 'reading.sqlite3'}"
    config.attributes["database_url"] = url
    command.upgrade(config, "0018_profile_reading_aids")
    command.upgrade(config, "head")

    from sqlalchemy import inspect

    engine = build_engine(url)
    try:
        columns = {
            column["name"]: column for column in inspect(engine).get_columns("profiles")
        }
        assert columns["font"]["type"].length == 120
    finally:
        engine.dispose()
