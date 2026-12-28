from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    Integer,
    String,
    Table,
    Text,
    Uuid,
    and_,
    delete,
    false,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine

from src.adapters.storage.database import metadata
from src.adapters.storage.pagination import decode_cursor, encode_cursor, pattern
from src.domain.profiles import Profile, ProfileSettings

profiles_table = Table(
    "profiles",
    metadata,
    Column("id", Uuid(), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("author", String(120)),
    Column("font", String(120), nullable=False),
    Column("font_size", Integer(), nullable=False),
    Column("bold", Boolean(), nullable=False),
    Column("line_spacing", Float(), nullable=False),
    Column("uppercase", Boolean(), nullable=False, server_default=false()),
    Column("letter_spacing", Integer()),
    Column("grayscale", Boolean(), nullable=False, server_default=false()),
    Column("preserve_script", Boolean(), nullable=False, server_default=false()),
    Column("box_source_bold", Boolean(), nullable=False, server_default=false()),
    Column("source_bold_emphasis", String(16)),
    Column(
        "source_underline_emphasis",
        String(16),
        nullable=False,
        server_default="preserve",
    ),
    Column("heading_font_size", Integer()),
    Column("page_layout", String(20)),
    Column("max_exercises_per_page", Integer()),
    Column("fit_tables", Boolean(), nullable=False, server_default=false()),
    Column("table_border_width", Float()),
    Column("reading_aids", JSON(none_as_null=True)),
    Column("transcriber_note", Text()),
    Column("black_title_banner", Boolean(), nullable=False, server_default=false()),
    Column("simplify_instructions", Boolean(), nullable=False, server_default=false()),
)


class ProfileRepository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list(self, limit: int | None = None) -> list[Profile]:
        statement = select(profiles_table).order_by(
            profiles_table.c.name, profiles_table.c.id
        )
        if limit is not None:
            statement = statement.limit(limit)
        with self.engine.connect() as connection:
            return [
                Profile.model_validate(row)
                for row in connection.execute(statement).mappings()
            ]

    def search(self, query, limit, cursor):
        table = profiles_table.c
        statement = select(profiles_table)
        if query:
            statement = statement.where(
                or_(
                    table.name.ilike(pattern(query), escape="\\"),
                    table.author.ilike(pattern(query), escape="\\"),
                )
            )
        position = decode_cursor(cursor, query)
        if position:
            name, identifier = position
            statement = statement.where(
                or_(table.name > name, and_(table.name == name, table.id > identifier))
            )
        with self.engine.connect() as conn:
            rows = (
                conn.execute(statement.order_by(table.name, table.id).limit(limit + 1))
                .mappings()
                .all()
            )
        selected = rows[:limit]
        return {
            "items": [Profile.model_validate(row) for row in selected],
            "next_cursor": encode_cursor(query, selected[-1].name, selected[-1].id)
            if len(rows) > limit
            else None,
        }

    def get(self, profile_id: UUID) -> Profile | None:
        statement = select(profiles_table).where(profiles_table.c.id == profile_id)
        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().one_or_none()
        return Profile.model_validate(row) if row is not None else None

    def create(self, settings: ProfileSettings) -> Profile:
        profile = Profile(id=uuid4(), **settings.model_dump())
        with self.engine.begin() as connection:
            connection.execute(insert(profiles_table).values(**profile.model_dump()))
        return profile

    def replace(self, profile_id: UUID, settings: ProfileSettings) -> Profile | None:
        values = settings.model_dump(exclude_unset=True)
        statement = (
            update(profiles_table)
            .where(profiles_table.c.id == profile_id)
            .values(**values)
            .returning(profiles_table)
        )
        with self.engine.begin() as connection:
            row = connection.execute(statement).mappings().one_or_none()
        return Profile.model_validate(row) if row is not None else None

    def delete(self, profile_id: UUID) -> bool:
        statement = delete(profiles_table).where(profiles_table.c.id == profile_id)
        with self.engine.begin() as connection:
            return connection.execute(statement).rowcount == 1
