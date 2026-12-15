"""Add durable 7TV Channel Points settings, pool and redemption queue."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0038"
down_revision: Union[str, None] = "0037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "seventv_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("streamer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("emote_set_id", sa.String(64)),
        sa.Column("pool_size", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("reward_cost", sa.Integer(), nullable=False, server_default="5000"),
        sa.Column("twitch_reward_id", sa.String(100)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("streamer_id", name="uq_seventv_settings_streamer"),
    )
    op.create_table(
        "seventv_redemptions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("settings_id", sa.Integer(), sa.ForeignKey("seventv_settings.id"), nullable=False),
        sa.Column("twitch_redemption_id", sa.String(100), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("user_input", sa.Text()),
        sa.Column("emote_id", sa.String(64)),
        sa.Column("alias", sa.String(100)),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("error_message", sa.Text()),
        sa.Column("redeemed_at", sa.DateTime(), nullable=False),
        sa.Column("processing_started_at", sa.DateTime()),
        sa.Column("processed_at", sa.DateTime()),
        sa.UniqueConstraint("twitch_redemption_id", name="uq_seventv_redemptions_twitch_id"),
    )
    op.create_index(
        "ix_seventv_redemptions_queue",
        "seventv_redemptions",
        ["settings_id", "status", "redeemed_at"],
    )
    op.create_table(
        "seventv_pool_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("settings_id", sa.Integer(), sa.ForeignKey("seventv_settings.id"), nullable=False),
        sa.Column("emote_id", sa.String(64), nullable=False),
        sa.Column("alias", sa.String(100), nullable=False),
        sa.Column("source_redemption_id", sa.BigInteger(), sa.ForeignKey("seventv_redemptions.id")),
        sa.Column("added_at", sa.DateTime(), nullable=False),
        sa.Column("removed_at", sa.DateTime()),
    )
    op.create_index(
        "ix_seventv_pool_entries_active",
        "seventv_pool_entries",
        ["settings_id", "removed_at"],
    )
    op.create_index(
        "ix_seventv_pool_entries_emote",
        "seventv_pool_entries",
        ["settings_id", "emote_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_seventv_pool_entries_emote", table_name="seventv_pool_entries")
    op.drop_index("ix_seventv_pool_entries_active", table_name="seventv_pool_entries")
    op.drop_table("seventv_pool_entries")
    op.drop_index("ix_seventv_redemptions_queue", table_name="seventv_redemptions")
    op.drop_table("seventv_redemptions")
    op.drop_table("seventv_settings")
