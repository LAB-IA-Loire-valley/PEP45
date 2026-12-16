"""Allow full local font family names."""

import sqlalchemy as sa
from alembic import op

revision = "0014_font_family"
down_revision = "0018_profile_reading_aids"


def upgrade():
    with op.batch_alter_table("profiles") as batch:
        batch.alter_column(
            "font",
            existing_type=sa.String(20),
            type_=sa.String(120),
            existing_nullable=False,
        )


def downgrade():
    with op.batch_alter_table("profiles") as batch:
        batch.alter_column(
            "font",
            existing_type=sa.String(120),
            type_=sa.String(20),
            existing_nullable=False,
        )
