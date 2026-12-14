"""Store the source pages that need a layout review."""

import sqlalchemy as sa
from alembic import op

revision = "0012_layout_review_pages"
down_revision = "0011_profile_title_banner"


def upgrade() -> None:
    op.add_column("adaptation_jobs", sa.Column("review_pages", sa.JSON()))


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "review_pages")
