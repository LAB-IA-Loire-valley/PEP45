"""Store an optional font size for reconstructed lesson titles."""

import sqlalchemy as sa
from alembic import op

revision = "0010_profile_heading_size"
down_revision = "0009_merge_profile_options"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("heading_font_size", sa.Integer()))


def downgrade() -> None:
    op.drop_column("profiles", "heading_font_size")
