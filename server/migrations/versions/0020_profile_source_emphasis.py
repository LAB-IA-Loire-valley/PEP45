"""Store the rendering selected for each pedagogical mark."""

import sqlalchemy as sa
from alembic import op

revision = "0020_profile_source_emphasis"
down_revision = "0019_profile_transcriber_note"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("source_bold_emphasis", sa.String(16)))
    op.add_column(
        "profiles",
        sa.Column(
            "source_underline_emphasis",
            sa.String(16),
            nullable=False,
            server_default="preserve",
        ),
    )


def downgrade() -> None:
    op.drop_column("profiles", "source_underline_emphasis")
    op.drop_column("profiles", "source_bold_emphasis")
