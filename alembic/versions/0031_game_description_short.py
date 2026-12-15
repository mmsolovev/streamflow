"""Add short Russian game descriptions and preserve legacy short values."""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import Column, Text


revision: str = "0031"
down_revision: Union[str, None] = "0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("game_metadata_igdb", Column("description_short", Text()))
    op.execute(
        """
        UPDATE game_metadata_igdb
        SET description_short = description_ru,
            description_ru = NULL
        WHERE description_short IS NULL
          AND description_ru IS NOT NULL
          AND char_length(description_ru) < 200
        """
    )


def downgrade() -> None:
    op.drop_column("game_metadata_igdb", "description_short")
