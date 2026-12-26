"""Keep slots occupied until the blocking HLTB library actually returns."""
import asyncio
from collections.abc import Callable
from typing import Any

from services.shared_requests import shared_read


class _Workers:
    def __init__(self):
        self.slots = asyncio.Semaphore(2)
        self.running: dict[tuple[str, str], asyncio.Future] = {}
        self.users = 0


_workers: dict[asyncio.AbstractEventLoop, _Workers] = {}


async def lookup[T](kind: str, name: str, search: Callable[[], T], *, timeout: float) -> T:
    loop = asyncio.get_running_loop()
    key = (kind, " ".join(name.casefold().split()))

    async def submit() -> T:
        state = _workers.setdefault(loop, _Workers())
        state.users += 1

        def cleanup():
            if not state.running and not state.users:
                _workers.pop(loop, None)

        def finished(future: asyncio.Future[Any]):
            if not future.cancelled():
                future.exception()  # Retrieve a late failure even after the caller timed out.
            del state.running[key]
            state.slots.release()
            cleanup()

        try:
            future = state.running.get(key)
            if future is None:
                await state.slots.acquire()
                try:
                    future = loop.run_in_executor(None, search)
                except BaseException:
                    state.slots.release()
                    raise
                state.running[key] = future
                future.add_done_callback(finished)
            return await asyncio.shield(future)
        finally:
            state.users -= 1
            cleanup()

    async with asyncio.timeout(timeout):
        return await shared_read("hltb-worker", key, submit)
