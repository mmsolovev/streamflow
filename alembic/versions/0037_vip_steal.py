"""Add durable VIP theft settings, pool and processing queue."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0037"
down_revision: Union[str, None] = "0036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vip_steal_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("streamer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pool_size", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("base_reward_cost", sa.Integer(), nullable=False, server_default="10000"),
        sa.Column("steal_20_cost", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("steal_40_cost", sa.Integer(), nullable=False, server_default="2000"),
        sa.Column("steal_60_cost", sa.Integer(), nullable=False, server_default="3000"),
        sa.Column("steal_80_cost", sa.Integer(), nullable=False, server_default="4000"),
        sa.Column("timeout_20_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("timeout_40_seconds", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("timeout_60_seconds", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("timeout_80_seconds", sa.Integer(), nullable=False, server_default="240"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("streamer_id", name="uq_vip_steal_settings_streamer"),
    )
    op.create_table(
        "vip_steal_pool_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("settings_id", sa.Integer(), sa.ForeignKey("vip_steal_settings.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_redemption_id", sa.BigInteger(), sa.ForeignKey("twitch_reward_redemptions.id")),
        sa.Column("granted_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime()),
        sa.Column("revoke_reason", sa.Text()),
    )
    op.create_index(
        "ix_vip_steal_pool_entries_settings_active",
        "vip_steal_pool_entries",
        ["settings_id", "revoked_at"],
    )
    op.create_index(
        "ix_vip_steal_pool_entries_user_active",
        "vip_steal_pool_entries",
        ["user_id", "revoked_at"],
    )
    op.create_table(
        "vip_steal_attempts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("settings_id", sa.Integer(), sa.ForeignKey("vip_steal_settings.id"), nullable=False),
        sa.Column("redemption_id", sa.BigInteger(), sa.ForeignKey("twitch_reward_redemptions.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("chance_percent", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("pool_entry_id", sa.BigInteger(), sa.ForeignKey("vip_steal_pool_entries.id")),
        sa.Column("error_message", sa.Text()),
        sa.Column("queued_at", sa.DateTime(), nullable=False),
        sa.Column("processing_started_at", sa.DateTime()),
        sa.Column("processed_at", sa.DateTime()),
        sa.UniqueConstraint("redemption_id", name="uq_vip_steal_attempts_redemption"),
    )
    op.create_index(
        "ix_vip_steal_attempts_queue",
        "vip_steal_attempts",
        ["settings_id", "status", "queued_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_vip_steal_attempts_queue", table_name="vip_steal_attempts")
    op.drop_table("vip_steal_attempts")
    op.drop_index("ix_vip_steal_pool_entries_user_active", table_name="vip_steal_pool_entries")
    op.drop_index("ix_vip_steal_pool_entries_settings_active", table_name="vip_steal_pool_entries")
    op.drop_table("vip_steal_pool_entries")
    op.drop_table("vip_steal_settings")
