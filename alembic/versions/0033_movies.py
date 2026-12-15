"""Add independent watched movies and episode tags."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0033"
down_revision: Union[str, None] = "0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "movies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("viewed_at", sa.DateTime(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("original_title", sa.Text(), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="movie"),
        sa.Column("series_title", sa.Text(), nullable=True),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("kinopoisk_rating", sa.Numeric(3, 1), nullable=True),
        sa.Column("imdb_rating", sa.Numeric(3, 2), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("kind IN ('movie', 'series')", name="ck_movies_kind"),
    )
    op.create_index("ix_movies_viewed_at", "movies", ["viewed_at"])
    op.create_index("ix_movies_kind", "movies", ["kind"])
    op.create_table(
        "movie_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("movie_id", sa.Integer(), sa.ForeignKey("movies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("movie_id", "name", name="uq_movie_tags_movie_name"),
    )
    op.create_index("ix_movie_tags_name", "movie_tags", ["name"])


def downgrade() -> None:
    op.drop_index("ix_movie_tags_name", table_name="movie_tags")
    op.drop_table("movie_tags")
    op.drop_index("ix_movies_kind", table_name="movies")
    op.drop_index("ix_movies_viewed_at", table_name="movies")
    op.drop_table("movies")
