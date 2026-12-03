"""Use a regular genre for Just Chatting stream tags."""

from typing import Sequence, Union

from alembic import op


revision: str = "0029"
down_revision: Union[str, None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO genres (name, slug, created_at)
        VALUES ('Общение', NULL, CURRENT_TIMESTAMP)
        ON CONFLICT (name) DO NOTHING
        """
    )
    op.execute(
        """
        DELETE FROM game_genres gg
        USING games g, genres old_genre
        WHERE gg.game_id = g.id
          AND gg.genre_id = old_genre.id
          AND lower(g.name) = 'just chatting'
          AND lower(old_genre.name) = 'just chatting'
        """
    )
    op.execute(
        """
        INSERT INTO game_genres (game_id, genre_id)
        SELECT g.id, genre.id
        FROM games g
        CROSS JOIN genres genre
        WHERE lower(g.name) = 'just chatting'
          AND genre.name = 'Общение'
        ON CONFLICT (game_id, genre_id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM game_genres
        WHERE genre_id = (SELECT id FROM genres WHERE name = 'Общение')
        """
    )
    op.execute("DELETE FROM genres WHERE name = 'Общение'")
