from contextlib import closing

import psycopg2
from sqlalchemy import create_engine, text

from database.models import Base
from .migrations import run_alembic, upgrade


def test_migrated_schema_matches_orm(pg_url):
    run_alembic(pg_url, "check")


def test_primary_keys_and_checks_match_orm(pg_url):
    # Alembic does not reliably compare PKs and CHECK expressions. Let the
    # same PostgreSQL server normalize both definitions, including casts.
    constraints = text("""
        SELECT c.relname, p.contype, CASE WHEN p.contype = 'c' THEN p.conname END,
               pg_get_constraintdef(p.oid)
        FROM pg_constraint p
        JOIN pg_class c ON c.oid = p.conrelid
        WHERE p.contype IN ('p', 'c') AND c.relnamespace = current_schema()::regnamespace
          AND c.relname <> 'alembic_version'
    """)
    engine = create_engine(pg_url.replace("+asyncpg", ""))
    try:
        with engine.connect() as conn:
            migrated = set(conn.execute(constraints))
            # All DDL below rolls back on connection close.
            conn.exec_driver_sql("CREATE SCHEMA orm_reference")
            conn.exec_driver_sql("SET LOCAL search_path TO orm_reference")
            Base.metadata.create_all(conn, checkfirst=False)
            assert migrated == set(conn.execute(constraints))
    finally:
        engine.dispose()


def test_0045_preserves_deadlines_and_quarantines_pending(pg_url):
    with closing(psycopg2.connect(pg_url.replace("+asyncpg", ""))) as admin:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute("CREATE DATABASE before_vip")
    url = pg_url.rsplit("/", 1)[0] + "/before_vip"
    upgrade(url, "0044")
    with closing(psycopg2.connect(url.replace("+asyncpg", ""))) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO lotto_rounds (status, draws, opened_at)
                VALUES ('finished', '[]', now()) RETURNING id
            """)
            rid, = cursor.fetchone()
            cursor.execute("""
                INSERT INTO lotto_tickets (round_id, twitch_id, name, numbers, won, vip_status, vip_until)
                VALUES (%s, '1', 'A', '[]', true, 'active', '2027-01-02'),
                       (%s, '2', 'B', '[]', true, 'pending', '2027-01-03')
            """, (rid, rid))
        upgrade(url, "0045")
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT vip_status, vip_until::date::text, vip_next_at = vip_until
                FROM lotto_tickets ORDER BY id
            """)
            assert cursor.fetchall() == [("active", "2027-01-02", True), ("review", "2027-01-03", None)]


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


def test_0050_preserves_owners_and_blocks_ambiguous_prizes(pg_url):
    with closing(psycopg2.connect(pg_url.replace("+asyncpg", ""))) as admin:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute("CREATE DATABASE before_registry")
    url = pg_url.rsplit("/", 1)[0] + "/before_registry"
    upgrade(url, "0049")
    with closing(psycopg2.connect(url.replace("+asyncpg", ""))) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO users(twitch_user_id) VALUES ('101'), ('2'), ('3'), ('4');
                INSERT INTO vip_steal_settings(streamer_id, created_at, updated_at)
                SELECT id, now(), now() FROM users WHERE twitch_user_id='101';
                INSERT INTO vip_steal_pool_entries(settings_id,user_id,granted_at)
                SELECT s.id, u.id, now() FROM vip_steal_settings s, users u
                WHERE u.twitch_user_id IN ('2', '3') ORDER BY u.id;
                INSERT INTO lotto_rounds (status, draws, opened_at)
                VALUES ('finished', '[]', now()) RETURNING id
            """)
            rid, = cursor.fetchone()
            cursor.execute("""
                INSERT INTO lotto_tickets (round_id,twitch_id,name,numbers,won,vip_status,broadcaster_id)
                VALUES (%s,'2','A','[]',true,'active','101'),
                       (%s,'4','B','[]',true,'review','101'),
                       (%s,'5','C','[]',true,'manual','101')
            """, (rid, rid, rid))
        upgrade(url, "0050")
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT twitch_id,source,reference FROM vip_ownership
                WHERE broadcaster_id='101' ORDER BY twitch_id
            """)
            assert cursor.fetchall() == [
                ("2", "conflict", "lotto:1,pool:1"), ("3", "pool", "2"), ("4", "lotto", "2"),
            ]
