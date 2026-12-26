"""Fence VIP operations and quarantine unconfirmed grants."""
from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = depends_on = None


def upgrade():
    op.add_column("lotto_tickets", sa.Column("vip_revision", sa.Integer, nullable=False, server_default="0"))
    op.add_column("lotto_tickets", sa.Column("vip_failures", sa.Integer, nullable=False, server_default="0"))
    op.add_column("lotto_tickets", sa.Column("vip_next_at", sa.DateTime))
    op.execute("UPDATE lotto_tickets SET vip_status = 'review' WHERE vip_status = 'pending'")
    op.execute("UPDATE lotto_tickets SET vip_next_at = vip_until WHERE vip_status = 'active'")
    op.drop_index("ix_lotto_due", table_name="lotto_tickets")
    op.create_index("ix_lotto_due", "lotto_tickets", ["vip_next_at", "id"],
                    postgresql_where=sa.text("vip_next_at IS NOT NULL"))
    op.create_index("uq_lotto_vip_account", "lotto_tickets", ["twitch_id"], unique=True,
                    postgresql_where=sa.text(
                        "vip_status IN ('checking', 'pending', 'active', 'removing', 'review')"
                    ))


def downgrade():
    # Older workers would treat an ambiguous VIP as their own. Keep it out of their queue.
    op.execute("UPDATE lotto_tickets SET vip_status = 'manual' "
               "WHERE vip_status IN ('pending', 'removing', 'review')")
    op.execute("UPDATE lotto_tickets SET vip_status = NULL, vip_until = NULL, "
               "vip_requested_at = NULL, broadcaster_id = NULL WHERE vip_status = 'checking'")
    op.drop_index("uq_lotto_vip_account", table_name="lotto_tickets")
    op.drop_index("ix_lotto_due", table_name="lotto_tickets")
    op.create_index("ix_lotto_due", "lotto_tickets", ["vip_until"],
                    postgresql_where=sa.text("vip_status IN ('active', 'pending')"))
    for column in ("vip_next_at", "vip_failures", "vip_revision"):
        op.drop_column("lotto_tickets", column)
