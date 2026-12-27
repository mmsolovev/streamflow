"""Start a private PostgreSQL cluster only when explicitly requested."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
from tempfile import TemporaryDirectory

import asyncpg
import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from database.db import AsyncSessionLocal

from .migrations import upgrade


@pytest.fixture(scope="session")
def pg_url():
    binaries = os.getenv("TEST_PG_BIN")
    if not binaries:
        pytest.skip("Set TEST_PG_BIN to the PostgreSQL bin directory")
    with TemporaryDirectory(prefix="streamflow-pg-") as directory:
        yield from _run_cluster(Path(directory), Path(binaries))


def _run_cluster(root, binaries):
    data = root / "data"
    password = secrets.token_hex(20)
    pwfile = root / "password"
    pwfile.write_text(password + "\n", encoding="ascii")
    try:
        subprocess.run([
            str(binaries / "initdb"), "-D", str(data), "-U", "tester",
            "--auth=scram-sha-256", f"--pwfile={pwfile}", "--no-locale", "-E", "UTF8",
        ], check=True)
    finally:
        pwfile.unlink()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (data / "postgresql.conf").open("a", encoding="ascii") as config:
        config.write(f"\nlisten_addresses='127.0.0.1'\nport={port}\nunix_socket_directories=''\n")

    ctl = [str(binaries / "pg_ctl"), "-D", str(data), "-w"]
    subprocess.run([*ctl, "-l", str(root / "postgres.log"), "start"], check=True)
    try:
        url = f"postgresql+asyncpg://tester:{password}@127.0.0.1:{port}/postgres"

        upgrade(url, "head")
        yield url
    finally:
        subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


@pytest.fixture
async def pg_sessions(pg_url, monkeypatch):
    """Isolate real commits across HTTP requests, workers and service sessions."""
    url = make_url(pg_url)
    admin = await asyncpg.connect(
        host=url.host, port=url.port, user=url.username, password=url.password, database="template1",
    )
    name = "case_" + secrets.token_hex(8)
    try:
        # Only the disposable cluster's postgres database has been migrated.
        await admin.execute(f"CREATE DATABASE {name} TEMPLATE postgres")
        engine = create_async_engine(
            url.set(database=name), connect_args={"server_settings": {"lock_timeout": "3s"}},
        )
        try:
            # All modules that imported the shared factory see this binding.
            monkeypatch.setitem(AsyncSessionLocal.kw, "bind", engine)
            yield AsyncSessionLocal
        finally:
            await engine.dispose()
            await admin.execute(f"DROP DATABASE {name}")
    finally:
        await admin.close()


@pytest.fixture
async def pg_session(pg_url):
    engine = create_async_engine(pg_url)
    try:
        async with engine.connect() as conn:
            # Repository commits release savepoints, never the outer transaction.
            transaction = await conn.begin()
            try:
                async with AsyncSessionLocal(bind=conn, join_transaction_mode="create_savepoint") as session:
                    yield session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
