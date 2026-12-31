"""Store capital display and character spacing."""

import sqlalchemy as sa
from alembic import op

revision = "0007_profile_character_spacing"
down_revision = "0006_profile_author"


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("uppercase", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("profiles", sa.Column("letter_spacing", sa.Integer()))


def downgrade() -> None:
    op.drop_column("profiles", "letter_spacing")
    op.drop_column("profiles", "uppercase")
