"""Keep the original display name for saved adaptations."""

import sqlalchemy as sa
from alembic import op

revision = "0015_document_name"
down_revision = "0014_font_family"


def upgrade():
    # Earlier recipe builds could add this column before the layout migrations.
    columns = sa.inspect(op.get_bind()).get_columns("adaptation_jobs")
    if any(column["name"] == "document_name" for column in columns):
        return
    op.add_column(
        "adaptation_jobs", sa.Column("document_name", sa.String(255), nullable=True)
    )


def downgrade():
    op.drop_column("adaptation_jobs", "document_name")
