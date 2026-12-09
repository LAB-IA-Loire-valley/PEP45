"""Create adaptation profiles."""

import sqlalchemy as sa
from alembic import op

revision = "0001_profiles"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("font", sa.String(20), nullable=False),
        sa.Column("font_size", sa.Integer(), nullable=False),
        sa.Column("bold", sa.Boolean(), nullable=False),
        sa.Column("line_spacing", sa.Float(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("profiles")
