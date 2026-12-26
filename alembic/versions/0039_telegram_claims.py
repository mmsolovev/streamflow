"""Durable Telegram claims, one active editor per announcement."""
from alembic import op
import sqlalchemy as sa

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

TABLE = "telegram_announcement_vods"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("claim_id", sa.UUID()))
    op.add_column(TABLE, sa.Column("claimed_at", sa.DateTime()))
    op.add_column(TABLE, sa.Column("requested_by_user_id", sa.Integer(),
                                  sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.create_index("uq_telegram_claimed_post", TABLE, ["announcement_id"],
                    unique=True, postgresql_where=sa.text("claim_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_telegram_claimed_post", table_name=TABLE)
    op.drop_column(TABLE, "requested_by_user_id")
    op.drop_column(TABLE, "claimed_at")
    op.drop_column(TABLE, "claim_id")
