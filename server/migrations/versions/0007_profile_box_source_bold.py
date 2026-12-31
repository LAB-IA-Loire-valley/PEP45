"""Store the option to frame source bold in exercises."""

import sqlalchemy as sa
from alembic import op

revision = "0007_profile_box_source_bold"
down_revision = "0006_profile_author"


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column(
            "box_source_bold", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("profiles", "box_source_bold")
