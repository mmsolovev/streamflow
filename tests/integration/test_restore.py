"""Exercise the PostgreSQL backup tools on the disposable cluster only."""
import os
from pathlib import Path
import secrets
import subprocess

import asyncpg
from sqlalchemy import text

from .migrations import upgrade


async def test_dump_restore_and_repeat_upgrade(pg_sessions, tmp_path):
    async with pg_sessions() as session:
        url = session.bind.url
        await session.execute(text("INSERT INTO games (name) VALUES ('Restore probe')"))
        await session.commit()
        revision = await session.scalar(text("SELECT version_num FROM alembic_version"))

    binaries = Path(os.environ["TEST_PG_BIN"])
    env = dict(os.environ, PGHOST=url.host, PGPORT=str(url.port),
               PGUSER=url.username, PGPASSWORD=url.password)
    archive = tmp_path / "backup.dump"
    subprocess.run([binaries / "pg_dump", "-Fc", "-f", archive, url.database], env=env, check=True)
    target = "restored_" + secrets.token_hex(8)
    admin = await asyncpg.connect(host=url.host, port=url.port, user=url.username,
                                  password=url.password, database="template1")
    try:
        await admin.execute(f"CREATE DATABASE {target} TEMPLATE template0")
        subprocess.run([binaries / "pg_restore", "--exit-on-error", "--single-transaction",
                        "-d", target, archive], env=env, check=True)
        restored = url.set(database=target)
        upgrade(restored.render_as_string(hide_password=False), "head")
        connection = await asyncpg.connect(host=url.host, port=url.port, user=url.username,
                                           password=url.password, database=target)
        try:
            assert await connection.fetchval("SELECT version_num FROM alembic_version") == revision
            assert await connection.fetchval("SELECT count(*) FROM games WHERE name='Restore probe'") == 1
        finally:
            await connection.close()
    finally:
        await admin.execute(f"DROP DATABASE IF EXISTS {target}")
        await admin.close()
