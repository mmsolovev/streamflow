"""Persistent chat lotto rounds and time-limited prizes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0044"
down_revision = "0043"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "lotto_rounds",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("draws", JSONB, nullable=False),
        sa.Column("opened_at", sa.DateTime, nullable=False),
        sa.Column("finished_at", sa.DateTime),
    )
    op.create_index("uq_lotto_active", "lotto_rounds", [sa.text("(1)")], unique=True,
                    postgresql_where=sa.text("status IN ('open', 'playing')"))
    op.create_table(
        "lotto_tickets",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("round_id", sa.Integer, sa.ForeignKey("lotto_rounds.id"), nullable=False),
        sa.Column("twitch_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("numbers", JSONB, nullable=False),
        sa.Column("won", sa.Boolean, nullable=False),
        sa.Column("vip_requested_at", sa.DateTime),
        sa.Column("vip_until", sa.DateTime),
        sa.Column("vip_status", sa.Text),
        sa.Column("broadcaster_id", sa.Text),
        sa.UniqueConstraint("round_id", "twitch_id", name="uq_lotto_player"),
    )
    op.create_index("ix_lotto_due", "lotto_tickets", ["vip_until"],
                    postgresql_where=sa.text("vip_status IN ('active', 'pending')"))


def downgrade():
    op.drop_table("lotto_tickets")
    op.drop_table("lotto_rounds")
