"""Coalesce overlapping requests on the same asyncio event loop."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any


@dataclass
class _Pending:
    task: asyncio.Task
    waiters: int = 0


_pending: dict[tuple[asyncio.AbstractEventLoop, str, Any], _Pending] = {}


async def shared_read[T](group: str, key: Any, fetch: Callable[[], Coroutine[Any, Any, T]]) -> T:
    """Share only overlapping reads. Never use for chat messages or other user actions."""
    identity = (asyncio.get_running_loop(), group, key)
    pending = _pending.get(identity)
    if pending is None or pending.task.done():
        pending = _pending[identity] = _Pending(asyncio.create_task(fetch()))
    pending.waiters += 1
    try:
        return await asyncio.shield(pending.task)
    finally:
        pending.waiters -= 1
        if not pending.waiters:
            if _pending.get(identity) is pending:
                del _pending[identity]
            if not pending.task.done():
                pending.task.cancel()
                await asyncio.gather(pending.task, return_exceptions=True)
