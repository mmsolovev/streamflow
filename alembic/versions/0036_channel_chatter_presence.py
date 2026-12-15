"""Store per-channel Twitch chat presence for !видел/!seen."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0036"
down_revision: Union[str, None] = "0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "channel_chatter_presence",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("broadcaster_twitch_id", sa.Text(), nullable=False),
        sa.Column("broadcaster_login", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "broadcaster_twitch_id",
            "user_id",
            name="uq_channel_chatter_presence_broadcaster_user",
        ),
    )
    op.create_index(
        "ix_channel_chatter_presence_broadcaster_last_seen",
        "channel_chatter_presence",
        ["broadcaster_twitch_id", "last_seen_at"],
    )
    op.create_index(
        "ix_channel_chatter_presence_user",
        "channel_chatter_presence",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_channel_chatter_presence_user",
        table_name="channel_chatter_presence",
    )
    op.drop_index(
        "ix_channel_chatter_presence_broadcaster_last_seen",
        table_name="channel_chatter_presence",
    )
    op.drop_table("channel_chatter_presence")
