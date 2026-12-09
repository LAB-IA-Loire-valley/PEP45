"""Store the selected pages of PDF jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0004_job_selected_pages"
down_revision = "0003_job_source_format"


def upgrade() -> None:
    op.add_column(
        "adaptation_jobs", sa.Column("selected_pages", sa.JSON(none_as_null=True))
    )


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "selected_pages")
