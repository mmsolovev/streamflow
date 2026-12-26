import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend.catalog_load import manual_refresh, shared_page
from backend.config import get_backend_settings


@pytest.mark.asyncio
async def test_public_pages_share_only_inflight_identical_reads():
    start, release = asyncio.Event(), asyncio.Event()

    async def slow():
        start.set()
        await release.wait()
        return "page"

    fetch = AsyncMock(side_effect=slow)
    first = asyncio.create_task(shared_page((1, "search"), fetch))
    await start.wait()
    second = asyncio.create_task(shared_page((1, "search"), fetch))
    cancelled = asyncio.create_task(shared_page((1, "search"), fetch))
    await asyncio.sleep(0)
    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    other = AsyncMock(return_value="other")
    assert await shared_page((2, "search"), other) == "other"
    release.set()
    assert await asyncio.gather(first, second) == ["page", "page"]
    fetch.assert_awaited_once()
    assert await shared_page((1, "search"), other) == "other"


@pytest.mark.asyncio
async def test_cancelled_owner_returns_control_to_waiting_readers():
    leader = asyncio.create_task(shared_page((1,), asyncio.Event().wait))
    await asyncio.sleep(0)
    reader = asyncio.create_task(shared_page((1,), AsyncMock(return_value="retried")))
    await asyncio.sleep(0)
    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader
    assert await asyncio.wait_for(reader, 1) == "retried"


@pytest.mark.asyncio
async def test_failed_read_does_not_poison_next_request():
    with pytest.raises(ValueError):
        await shared_page((1,), AsyncMock(side_effect=ValueError))
    assert await shared_page((1,), AsyncMock(return_value=123)) == 123


@pytest.mark.asyncio
async def test_distinct_pages_wait_without_calling_the_repository(monkeypatch):
    monkeypatch.setattr(get_backend_settings(), "backend_catalog_read_limit", 1)
    release = asyncio.Event()
    first = asyncio.create_task(shared_page((1,), release.wait))
    await asyncio.sleep(0)
    fetch = AsyncMock(return_value=42)
    queued = asyncio.create_task(shared_page((2,), fetch))
    await asyncio.sleep(0)
    fetch.assert_not_awaited()
    release.set()
    assert await asyncio.gather(first, queued) == [True, 42]


def test_manual_refresh_limits_release_after_failure(monkeypatch):
    monkeypatch.setattr(get_backend_settings(), "backend_game_refresh_limit", 2)
    with pytest.raises(RuntimeError):
        with manual_refresh(1), manual_refresh(2):
            with pytest.raises(HTTPException) as duplicate:
                with manual_refresh(1):
                    pytest.fail("duplicate refresh")
            assert duplicate.value.status_code == 409
            with pytest.raises(HTTPException) as busy:
                with manual_refresh(3):
                    pytest.fail("capacity exceeded")
            assert busy.value.status_code == 429
            raise RuntimeError()
    with manual_refresh(1), manual_refresh(3):
        pass
