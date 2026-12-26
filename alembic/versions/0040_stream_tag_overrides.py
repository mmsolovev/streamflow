"""Preserve existing stream tags and record explicit editor decisions."""
from alembic import op
import sqlalchemy as sa

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stream_tag_overrides",
        sa.Column("stream_id", sa.Integer(), sa.ForeignKey("streams.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.Integer(), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.CheckConstraint("decision IN ('legacy', 'include', 'exclude')", name="ck_stream_tag_decision"),
    )
    op.create_index("ix_stream_tag_overrides_tag_id", "stream_tag_overrides", ["tag_id"])
    op.execute("""
        INSERT INTO stream_tag_overrides (stream_id, tag_id, decision)
        SELECT stream_id, tag_id, 'legacy' FROM stream_tags
    """)


def downgrade() -> None:
    # Keep the visible snapshot. Older code cannot represent exclusions.
    op.drop_table("stream_tag_overrides")
