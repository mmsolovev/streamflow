"""Add unified tags and independent game/stream tag links."""

from typing import Sequence, Union

from alembic import op


revision: str = "0030"
down_revision: Union[str, None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tags (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            tag_type VARCHAR(20) NOT NULL,
            slug TEXT,
            abbreviation TEXT,
            created_at TIMESTAMP,
            CONSTRAINT uq_tags_name_type UNIQUE (name, tag_type),
            CONSTRAINT ck_tags_type CHECK (tag_type IN ('genre', 'platform', 'stream'))
        )
        """
    )
    op.execute("CREATE INDEX ix_tags_type ON tags (tag_type)")
    op.execute(
        """
        CREATE TABLE game_tags (
            game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            CONSTRAINT uq_game_tags UNIQUE (game_id, tag_id),
            PRIMARY KEY (game_id, tag_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_game_tags_tag_id ON game_tags (tag_id)")
    op.execute(
        """
        CREATE TABLE stream_tags (
            stream_id INTEGER NOT NULL REFERENCES streams(id) ON DELETE CASCADE,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            CONSTRAINT uq_stream_tags UNIQUE (stream_id, tag_id),
            PRIMARY KEY (stream_id, tag_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_stream_tags_tag_id ON stream_tags (tag_id)")

    op.execute(
        """
        INSERT INTO tags (name, tag_type, slug, abbreviation, created_at)
        SELECT name, 'genre', slug, abbreviation, created_at
        FROM genres
        WHERE lower(name) NOT IN ('общение', 'just chatting', 'irl')
        ON CONFLICT (name, tag_type) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO tags (name, tag_type, slug, abbreviation, created_at)
        SELECT name, 'platform', slug, abbreviation, created_at
        FROM platforms
        ON CONFLICT (name, tag_type) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO tags (name, tag_type, created_at)
        VALUES ('Общение', 'stream', CURRENT_TIMESTAMP),
               ('IRL', 'stream', CURRENT_TIMESTAMP),
               ('Кооп', 'stream', CURRENT_TIMESTAMP)
        ON CONFLICT (name, tag_type) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO game_tags (game_id, tag_id)
        SELECT gg.game_id, t.id
        FROM game_genres gg
        JOIN genres g ON g.id = gg.genre_id
        JOIN tags t ON t.name = g.name AND t.tag_type = 'genre'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO game_tags (game_id, tag_id)
        SELECT gp.game_id, t.id
        FROM game_platforms gp
        JOIN platforms p ON p.id = gp.platform_id
        JOIN tags t ON t.name = p.name AND t.tag_type = 'platform'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO stream_tags (stream_id, tag_id)
        SELECT DISTINCT sg.stream_id, gt.tag_id
        FROM stream_games sg
        JOIN game_tags gt ON gt.game_id = sg.game_id
        JOIN tags t ON t.id = gt.tag_id AND t.tag_type = 'genre'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute("DROP TABLE game_genres")
    op.execute("DROP TABLE game_platforms")
    op.execute("DROP TABLE genres")
    op.execute("DROP TABLE platforms")
    op.execute(
        """
        INSERT INTO stream_tags (stream_id, tag_id)
        SELECT DISTINCT sg.stream_id, t.id
        FROM stream_games sg
        JOIN games g ON g.id = sg.game_id
        JOIN tags t ON t.name = 'Общение' AND t.tag_type = 'stream'
        WHERE lower(g.name) IN ('just chatting', 'общение')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO stream_tags (stream_id, tag_id)
        SELECT DISTINCT s.id, t.id
        FROM streams s
        LEFT JOIN stream_games sg ON sg.stream_id = s.id
        LEFT JOIN games g ON g.id = sg.game_id
        JOIN tags t ON t.name = 'IRL' AND t.tag_type = 'stream'
        WHERE lower(coalesce(s.title, '')) LIKE '%irl%'
           OR lower(coalesce(g.name, '')) = 'irl'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO stream_tags (stream_id, tag_id)
        SELECT DISTINCT sos.stream_id, t.id
        FROM streamers_on_stream sos
        JOIN tags t ON t.name = 'Кооп' AND t.tag_type = 'stream'
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS stream_tags")
    op.execute("DROP TABLE IF EXISTS game_tags")
    op.execute("DROP TABLE IF EXISTS tags")
