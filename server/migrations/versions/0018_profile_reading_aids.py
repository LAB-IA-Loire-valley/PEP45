"""Store optional reading aids and their palettes."""

import sqlalchemy as sa
from alembic import op

revision = "0018_profile_reading_aids"
down_revision = "0017_profile_exercise_limit"


def upgrade() -> None:
    op.add_column(
        "profiles", sa.Column("reading_aids", sa.JSON(none_as_null=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("profiles", "reading_aids")
