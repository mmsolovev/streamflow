"""Периодическая синхронизация доступности Twitch VOD."""

from __future__ import annotations

import asyncio
import time

import config.settings as settings
from runtime.queries import stream_is_live
from services.vod_archive import run as sync_vods
from utils.logger import get_logger

logger = get_logger("recording.archive_sync")


class RecordingArchiveSyncWorker:
    """Синхронизирует архив Twitch при старте бота и по заданному интервалу."""

    def __init__(self, interval_seconds: int | None = None, live_interval_seconds: int | None = None):
        self.interval_seconds = max(
            int(interval_seconds or settings.TWITCH_VOD_ARCHIVE_SYNC_INTERVAL_SECONDS),
            300,
        )
        self.live_interval_seconds = max(
            int(live_interval_seconds or settings.TWITCH_VOD_LIVE_SYNC_INTERVAL_SECONDS),
            900,
        )
        self.poll_seconds = 60
        self._task: asyncio.Task | None = None
        self._stopping = False
        self._last_sync_at: float | None = None
        self._retry_at: float | None = None

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stopping = False
        self._task = asyncio.get_running_loop().create_task(
            self._run(), name="twitch-vod-archive-sync"
        )
        logger.info(
            "Twitch VOD archive sync started (live_interval=%ss, archive_interval=%ss)",
            self.live_interval_seconds,
            self.interval_seconds,
        )

    async def stop(self) -> None:
        self._stopping = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    _is_stream_live = staticmethod(stream_is_live)

    async def _run(self) -> None:
        while not self._stopping:
            try:
                live = await self._is_stream_live()
                interval = self.live_interval_seconds if live else self.interval_seconds
                now = time.monotonic()
                due = self._last_sync_at is None or now - self._last_sync_at >= interval
                retry_due = self._retry_at is None or now >= self._retry_at
                if due and retry_due:
                    completed = await sync_vods()
                    if completed:
                        self._last_sync_at = time.monotonic()
                        self._retry_at = None
                        logger.info(
                            "Twitch VOD sync completed (mode=%s, interval=%ss)",
                            "live" if live else "archive",
                            interval,
                        )
                    else:
                        logger.warning("Twitch VOD sync skipped; verify Twitch API credentials")
                        self._retry_at = time.monotonic() + 300
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Twitch VOD archive synchronization failed")
                self._retry_at = time.monotonic() + 300
            await asyncio.sleep(self.poll_seconds)
