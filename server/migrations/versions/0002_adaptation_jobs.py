"""Create persistent adaptation jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0002_adaptation_jobs"
down_revision = "0001_profiles"


def upgrade() -> None:
    op.create_table(
        "adaptation_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("profile_snapshot", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("claim_id", sa.Uuid()),
        sa.Column("lease_until", sa.Float()),
        sa.Column("error", sa.String(240)),
    )
    op.create_index(
        "ix_adaptation_jobs_pending", "adaptation_jobs", ["status", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_adaptation_jobs_pending", table_name="adaptation_jobs")
    op.drop_table("adaptation_jobs")
