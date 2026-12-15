"""Normalize movie recording links and preserve imported URLs."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0034"
down_revision: Union[str, None] = "0033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "movie_recordings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("movie_id", sa.Integer(), sa.ForeignKey("movies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("movie_id", "url", name="uq_movie_recordings_movie_url"),
    )
    op.create_index("ix_movie_recordings_url", "movie_recordings", ["url"])
    op.execute(
        """
        INSERT INTO movie_recordings (movie_id, url, created_at)
        SELECT id, url, COALESCE(created_at, NOW())
        FROM movies
        WHERE url IS NOT NULL AND btrim(url) <> ''
        """
    )


def downgrade() -> None:
    op.drop_index("ix_movie_recordings_url", table_name="movie_recordings")
    op.drop_table("movie_recordings")
