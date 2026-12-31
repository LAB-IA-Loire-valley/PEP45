from alembic import context

from src.adapters.storage.database import build_engine
from src.adapters.storage.jobs import jobs as jobs
from src.adapters.storage.profiles import profiles_table

engine = build_engine(context.config.attributes.get("database_url"))

if context.is_offline_mode():
    context.configure(
        url=engine.url,
        target_metadata=profiles_table.metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=profiles_table.metadata
        )
        with context.begin_transaction():
            context.run_migrations()
