"""Store the optional maximum number of exercises on a sheet."""

import sqlalchemy as sa
from alembic import op

revision = "0017_profile_exercise_limit"
down_revision = "0016_profile_page_layout"


def upgrade() -> None:
    op.add_column(
        "profiles", sa.Column("max_exercises_per_page", sa.Integer(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("profiles", "max_exercises_per_page")
