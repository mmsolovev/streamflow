from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.security import maintenance


class FakeResult:
    def __init__(self, rowcount):
        self.rowcount = rowcount


class FakeSession:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.statement = None
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statement = statement
        return FakeResult(self.rowcount)

    async def commit(self):
        self.committed = True


@pytest.mark.asyncio
@pytest.mark.parametrize(("rowcount", "expected"), [(3, 3), (0, 0), (None, 0)])
async def test_cleanup_expired_sessions_deletes_expired_and_returns_rowcount(
    monkeypatch, rowcount, expected
):
    session = FakeSession(rowcount)
    monkeypatch.setattr(maintenance, "AsyncSessionLocal", lambda: session)

    assert await maintenance.cleanup_expired_sessions() == expected

    sql = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "DELETE FROM web_sessions" in sql
    assert "expires_at" in sql
    assert session.committed


@pytest.mark.asyncio
async def test_cleanup_loop_propagates_cancellation(monkeypatch):
    cleanup = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(maintenance, "cleanup_expired_sessions", cleanup)
    monkeypatch.setattr(
        maintenance,
        "get_backend_settings",
        lambda: type("Settings", (), {"backend_session_cleanup_interval_seconds": 10})(),
    )

    with pytest.raises(asyncio.CancelledError):
        await maintenance.cleanup_expired_sessions_loop()

    cleanup.assert_awaited_once()
