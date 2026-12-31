"""Store an optional ISBN or EAN reference for adaptation jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0005_job_book_reference"
down_revision = "0004_job_selected_pages"


def upgrade() -> None:
    op.add_column("adaptation_jobs", sa.Column("isbn_ean", sa.String(13)))


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "isbn_ean")
