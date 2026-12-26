"""Sandbox isolation checks. Never start a bot or use the developer's database."""
import asyncio
import subprocess
import sys
from pathlib import Path

import pytest

from sandbox import launch, worker


@pytest.mark.asyncio
async def test_single_fault_is_consumed_before_concurrent_call():
    from sandbox.sources import Failure, Scenario, Sources

    sources = Sources()
    sources.scenarios["gpt"] = Scenario(mode="429", delay_ms=25, once=True)
    results = await asyncio.gather(sources.gpt("first"), sources.gpt("second"), return_exceptions=True)
    assert isinstance(results[0], Failure) and results[0].mode == "429"
    assert "second" in results[1]
    assert sources.history[-1]["ms"] >= 15
    assert sources.scenarios["gpt"] == Scenario()
    assert "first" not in str(sources.history)


@pytest.mark.asyncio
async def test_interrupted_export_releases_lock(monkeypatch):
    from fastapi import HTTPException
    from sandbox import fixtures
    from sandbox.sources import Scenario, Sources

    started = asyncio.Event()

    async def rows():
        started.set()
        return []

    monkeypatch.setattr(fixtures, "sheet_rows", rows)
    sources = Sources()
    sources.scenarios["sheets"] = Scenario(delay_ms=3000, once=True)
    task = asyncio.create_task(sources.run("export"))
    await asyncio.wait_for(started.wait(), timeout=2)
    try:
        with pytest.raises(HTTPException) as error:
            await sources.run("import")
        assert error.value.status_code == 409
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert sources.running is None
    assert sources.history[0]["result"] == "cancelled"
    await sources.run("export")


def test_no_inherited_credentials(monkeypatch):
    for name in ("DATABASE_URL", "TELEGRAM_BOT_TOKEN", "NODE_OPTIONS", "PYTHONPATH",
                 "VITE_API_BASE_URL", "OPENROUTER_API_KEY", "TWITCH_TOKEN"):
        monkeypatch.setenv(name, "local-secret")
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    env = launch.clean_env()
    assert "local-secret" not in env.values()
    assert env["TELEGRAM_ENABLED"] == "false"
    assert env["PYTHON_DOTENV_DISABLED"] == "1"


def test_mirror_only_copies_source(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("config/settings.py", "config/credentials.json", ".env", "storage/logs/token",
                 "alembic.ini", "backend/app.py", "sandbox/worker.py"):
        path = source / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    monkeypatch.setattr(launch, "ROOT", source)
    files = launch.sources()
    assert {p.as_posix() for p in files} == {
        "config/settings.py", "backend/app.py", "alembic.ini", "sandbox/worker.py",
    }


@pytest.mark.parametrize("bad", ["other:15439", "127.0.0.1:5432", "localhost:15439"])
def test_reject_unexpected_postgres(bad):
    url = "postgresql+asyncpg://sf_sandbox:fake@127.0.0.1:15439/sandbox_1234567890abcdef"
    assert worker.validate(url).port == 15439
    for invalid in (url.replace("127.0.0.1:15439", bad), url + "?host=other", url.replace("sandbox_1", "prod_1")):
        with pytest.raises(RuntimeError):
            worker.validate(invalid)


def test_network_guard_is_process_local():
    # No real destination. Test synchronously and via the Windows Proactor too.
    code = """
import asyncio, runpy, socket, sys
runpy.run_path(sys.argv[1])["guard"](15439)
async def check():
    for operation in (lambda: socket.create_connection(("127.0.0.1", 1)),
                      lambda: socket.getaddrinfo("offline.invalid", 443)):
        try:
            operation()
        except PermissionError:
            pass
        else:
            raise AssertionError("network not blocked")
    try:
        await asyncio.open_connection("127.0.0.1", 1)
    except PermissionError:
        return
    raise AssertionError("async network not blocked")
asyncio.run(check())
"""
    subprocess.run([sys.executable, "-I", "-c", code, str(Path(worker.__file__).resolve())],
                   check=True, timeout=15, env=launch.clean_env())
