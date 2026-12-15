"""Store the selected page layout."""

import sqlalchemy as sa
from alembic import op

revision = "0016_profile_page_layout"
down_revision = "0013_profile_instruction"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("page_layout", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "page_layout")
