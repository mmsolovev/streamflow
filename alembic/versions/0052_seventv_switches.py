"""Archive active 7TV set changes separately from membership events."""
import sqlalchemy as sa
from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "seventv_switches",
        sa.Column("channel", sa.Text(), primary_key=True),
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("old_set_id", sa.Text()),
        sa.Column("new_set_id", sa.Text()),
    )
    # Revisit the entire window even if the emote feed has not changed.
    op.execute("UPDATE seventv_sync SET scanned_at = NULL, next_attempt = CURRENT_TIMESTAMP AT TIME ZONE 'UTC'")


def downgrade():
    op.drop_table("seventv_switches")
