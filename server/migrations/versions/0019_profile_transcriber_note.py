"""Store the optional note shown in adaptations from a profile."""

import sqlalchemy as sa
from alembic import op

revision = "0019_profile_transcriber_note"
down_revision = "0015_document_name"


def upgrade() -> None:
    op.add_column("profiles", sa.Column("transcriber_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "transcriber_note")
