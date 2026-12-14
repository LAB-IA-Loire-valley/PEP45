import sqlalchemy as sa
from alembic import op

revision = "0011_profile_title_banner"
down_revision = "0010_profile_heading_size"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column(
            "black_title_banner",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("profiles", "black_title_banner")
