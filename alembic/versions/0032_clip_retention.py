"""Track clip checks and hide clips removed from Twitch."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0032"
down_revision: Union[str, None] = "0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("clips", sa.Column("last_checked_at", sa.DateTime(), nullable=True))
    op.add_column(
        "clips",
        sa.Column("missing_checks", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("clips", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.create_index("ix_clips_deleted_at", "clips", ["deleted_at"])

    # Existing rows were already obtained from Twitch, so they start as
    # healthy and can enter the regular age-based metrics rotation.
    op.execute("UPDATE clips SET last_checked_at = COALESCE(synced_at, created_at)")


def downgrade() -> None:
    op.drop_index("ix_clips_deleted_at", table_name="clips")
    op.drop_column("clips", "deleted_at")
    op.drop_column("clips", "missing_checks")
    op.drop_column("clips", "last_checked_at")
