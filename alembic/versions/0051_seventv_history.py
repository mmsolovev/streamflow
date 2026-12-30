"""Keep 7TV set events after they leave the public feed."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "seventv_events",
        sa.Column("channel", sa.Text(), primary_key=True),
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("set_id", sa.Text(), nullable=False),
        sa.Column("emote_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("old_alias", sa.Text()),
        sa.Column("alias", sa.Text()),
    )
    op.create_index("ix_seventv_events_time", "seventv_events", ["channel", "created_at", "id"])
    op.create_index("ix_seventv_events_emote", "seventv_events", ["channel", "emote_id"])
    op.create_table(
        "seventv_sync",
        sa.Column("channel", sa.Text(), primary_key=True),
        sa.Column("next_attempt", sa.DateTime(), nullable=False),
        sa.Column("synced_at", sa.DateTime()),
        sa.Column("scanned_at", sa.DateTime()),
        sa.Column("head_ids", JSONB()),
        sa.Column("failed", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade():
    op.drop_table("seventv_sync")
    op.drop_table("seventv_events")
