"""Support indexed lookup of the latest post-stream job."""
from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_telegram_vods_latest", "telegram_announcement_vods",
        [sa.text("stream_ended_at DESC NULLS LAST"), sa.text("id DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_telegram_vods_latest", table_name="telegram_announcement_vods")
