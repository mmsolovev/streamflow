import asyncio
from unittest.mock import AsyncMock

import pytest

from config.settings import _chat_delay_multiplier
from services import chat_service
from utils.delays import with_reply_delay
from utils.inflight import run_once


@pytest.mark.parametrize("value, expected", [
    ("0", 0), ("1", 1), ("0.25", 0.25), ("", 0.4), ("nan", 0.4), ("-1", 0.4), ("inf", 0.4),
])
def test_delay_configuration(value, expected):
    assert _chat_delay_multiplier(value) == expected


async def test_lookup_and_pause_can_progress_together():
    lookup_started = asyncio.Event()
    pause_started = asyncio.Event()

    async def lookup():
        lookup_started.set()
        await pause_started.wait()
        return "reply"

    async def pause():
        pause_started.set()
        await lookup_started.wait()

    async with asyncio.timeout(2):
        assert await with_reply_delay(lookup(), pause) == "reply"


async def test_lookup_failure_does_not_leave_timer():
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def lookup():
        await started.wait()
        raise TimeoutError

    async def pause():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    with pytest.raises(TimeoutError):
        await with_reply_delay(lookup(), pause)
    assert stopped.is_set()


async def test_duplicate_cancel_does_not_cancel_hltb_lookup():
    release = asyncio.Event()
    owner = asyncio.create_task(run_once("hl", release.wait))
    await asyncio.sleep(0)
    duplicate = asyncio.create_task(run_once("hl", release.wait))
    await asyncio.sleep(0)
    duplicate.cancel()
    with pytest.raises(asyncio.CancelledError):
        await duplicate
    release.set()
    assert await owner


async def test_recommendation_waiter_cancel_keeps_combined_reply(monkeypatch):
    release = asyncio.Event()

    async def wait(_):
        await release.wait()

    from types import SimpleNamespace
    monkeypatch.setattr(chat_service, "asyncio", SimpleNamespace(
        sleep=wait, shield=asyncio.shield, create_task=asyncio.create_task,
    ))
    send = AsyncMock()
    chat_service.ensure_recommendation_batch("channel", send)
    queue = chat_service.queue_recommendation_chat_message
    first = asyncio.create_task(queue("channel", "a", "one", True))
    second = asyncio.create_task(queue("channel", "b", "two", True))
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    release.set()
    await second
    send.assert_awaited_once_with("a, b | добавлено игр 2")
    assert "channel" not in chat_service._batches
