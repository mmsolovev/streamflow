from contextlib import closing

import psycopg2

from .migrations import upgrade


def test_0040_preserves_unknown_origins(pg_url):
    with closing(psycopg2.connect(pg_url.replace("+asyncpg", ""))) as admin:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute("CREATE DATABASE before_tags")
    url = pg_url.rsplit("/", 1)[0] + "/before_tags"
    upgrade(url, "0039")
    with closing(psycopg2.connect(url.replace("+asyncpg", ""))) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO streams (external_id) VALUES ('historical') RETURNING id")
            sid, = cursor.fetchone()
            cursor.execute("INSERT INTO tags (name, tag_type) VALUES ('Historical', 'stream') RETURNING id")
            tid, = cursor.fetchone()
            cursor.execute("INSERT INTO stream_tags (stream_id, tag_id) VALUES (%s, %s)", (sid, tid))
        upgrade(url, "0040")
        with conn.cursor() as cursor:
            cursor.execute("SELECT stream_id, tag_id FROM stream_tags")
            assert cursor.fetchall() == [(sid, tid)]
            cursor.execute("SELECT stream_id, tag_id, decision FROM stream_tag_overrides")
            assert cursor.fetchall() == [(sid, tid, "legacy")]


def test_0007_only_merges_verified_duplicates(pg_url):
    # Separate database so this test never rewinds the shared schema.
    with closing(psycopg2.connect(pg_url.replace("+asyncpg", ""))) as admin:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute("CREATE DATABASE historical")
    url = pg_url.rsplit("/", 1)[0] + "/historical"
    upgrade(url, "0006")
    with closing(psycopg2.connect(url.replace("+asyncpg", ""))) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO games (id, name) VALUES
                    (452, 'MATRESHKA'), (624, 'Matreshka'),
                    (1196, 'INSIDE'), (57, 'Unrelated'),
                    (600, 'Sleep Awake'), (472, 'DIRECTIVE 8020')
            """)
            cursor.execute("""
                INSERT INTO game_stats (game_id, streamed_hours, synced_at)
                VALUES (624, 1.75, now()), (57, 0.5, now())
            """)
        upgrade(url, "0007")
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, name FROM games ORDER BY id")
            assert cursor.fetchall() == [
                (57, "Unrelated"), (452, "MATRESHKA"), (472, "DIRECTIVE 8020"),
                (600, "Sleep Awake"), (1196, "INSIDE"),
            ]
            cursor.execute("SELECT game_id, duration_minutes FROM game_stats ORDER BY game_id")
            assert cursor.fetchall() == [(57, 30), (452, 105)]
