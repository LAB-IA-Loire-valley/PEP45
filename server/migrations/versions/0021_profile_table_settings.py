"""Store the width adaptation and border settings for tables."""

import sqlalchemy as sa
from alembic import op

revision = "0021_profile_table_settings"
down_revision = "0020_profile_source_emphasis"


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column(
            "fit_tables", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("profiles", sa.Column("table_border_width", sa.Float()))


def downgrade() -> None:
    op.drop_column("profiles", "table_border_width")
    op.drop_column("profiles", "fit_tables")
