"""Allow a shared worker to process document conversions independently of profiles."""

import sqlalchemy as sa
from alembic import op

revision = "0022_document_conversions"
down_revision = "0021_profile_table_settings"


def upgrade() -> None:
    with op.batch_alter_table("adaptation_jobs") as batch:
        batch.add_column(sa.Column("target_format", sa.String(4)))
        batch.alter_column("profile_snapshot", existing_type=sa.JSON(), nullable=True)
        batch.create_check_constraint(
            "ck_job_input",
            "(target_format IS NULL AND profile_snapshot IS NOT NULL) OR "
            "(target_format IN ('docx', 'pdf', 'xml', 'pptx') AND profile_snapshot IS NULL)",
        )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM adaptation_jobs WHERE target_format IS NOT NULL")
    ):
        raise RuntimeError(
            "La base contient des conversions. Conservez ces données avant de revenir à la version précédente."
        )
    with op.batch_alter_table("adaptation_jobs") as batch:
        batch.drop_constraint("ck_job_input", type_="check")
        batch.drop_column("target_format")
        batch.alter_column("profile_snapshot", existing_type=sa.JSON(), nullable=False)
