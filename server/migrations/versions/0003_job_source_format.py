"""Store the source format of queued jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0003_job_source_format"
down_revision = "0002_adaptation_jobs"


def upgrade() -> None:
    op.add_column(
        "adaptation_jobs",
        sa.Column("source_format", sa.String(4), nullable=False, server_default="docx"),
    )


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "source_format")
