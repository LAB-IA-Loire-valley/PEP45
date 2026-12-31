"""Allow profiles to opt in to simplifying PDF instructions."""

import sqlalchemy as sa
from alembic import op

revision = "0013_profile_instruction"
down_revision = "0012_layout_review_pages"


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column(
            "simplify_instructions",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("profiles", "simplify_instructions")
