"""Preserve original titles of TV series separately from episode titles."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0035"
down_revision: Union[str, None] = "0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("movies", sa.Column("series_original_title", sa.Text(), nullable=True))
    # These rows were imported before the separate series title was persisted.
    # For a one-row series the existing original title is the series title;
    # Lost is the exception because its rows already contain episode titles.
    op.execute(
        """
        UPDATE movies
        SET series_original_title = original_title
        WHERE kind = 'series'
          AND season_number IS NULL
          AND episode_number IS NULL
          AND original_title IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE movies
        SET series_original_title = 'Lost'
        WHERE kind = 'series' AND series_title = 'Остаться в живых'
        """
    )


def downgrade() -> None:
    op.drop_column("movies", "series_original_title")
