"""Run explicitly with pytest -s. No real chat, provider or network calls."""
import asyncio
from statistics import median
from time import perf_counter

from utils.delays import custom_delay, with_reply_delay


async def test_reply_latency():
    async def lookup(seconds):
        await asyncio.sleep(seconds)
        return "reply"

    async def pause():
        return await custom_delay(0.4, 3.2, 3.2)

    async def sample(seconds, overlap):
        started = perf_counter()
        if overlap:
            result = await with_reply_delay(lookup(seconds), pause)
        else:
            await custom_delay(1, 3.2, 3.2)
            result = await lookup(seconds)
        assert result == "reply"
        return perf_counter() - started

    for seconds in (0.05, 2):
        for overlap in (False, True):
            samples = await asyncio.gather(*(sample(seconds, overlap) for _ in range(20)))
            print(f"lookup={seconds}s overlap={overlap} n=20 median={median(samples):.3f}s")
