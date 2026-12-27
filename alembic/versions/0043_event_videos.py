"""YouTube highlights for annual events."""
import sqlalchemy as sa
from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "event_videos",
        sa.Column("year", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("youtube_id", sa.String(11), nullable=False),
    )


def downgrade():
    op.drop_table("event_videos")
