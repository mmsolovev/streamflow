"""Small covering index for winner history and public version checks."""
from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = depends_on = None


def upgrade():
    op.create_index("ix_lotto_winners", "lotto_tickets", ["round_id", "id"],
                    postgresql_include=["vip_revision"], postgresql_where=sa.text("won IS TRUE"))


def downgrade():
    op.drop_index("ix_lotto_winners", table_name="lotto_tickets")
