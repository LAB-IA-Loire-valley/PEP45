"""Store grayscale text and script preservation options."""

import sqlalchemy as sa
from alembic import op

revision = "0008_profile_grayscale_script"
down_revision = "0007_profile_character_spacing"


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("grayscale", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "profiles",
        sa.Column(
            "preserve_script", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("profiles", "preserve_script")
    op.drop_column("profiles", "grayscale")
