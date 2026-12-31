"""Store the optional author of an adaptation profile."""

import sqlalchemy as sa
from alembic import op

revision = "0006_profile_author"
down_revision = "0005_job_book_reference"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("author", sa.String(120)))


def downgrade() -> None:
    op.drop_column("profiles", "author")
