"""Синхронизация `stream_recordings` с архивом Twitch.

Запуск:
    python -m pipeline.orchestrator.sync_vods

Правила:
  1. Точное совпадение: VOD `stream_id` == `streams.external_id`. Это
     единственный надёжный способ отличить записи реконнектов.
  2. Fallback по времени — только для legacy-стримов без записи (и строк
     без `external_id`): раньше связь определялась по широкому окну.
  3. Записи, которых больше нет в архиве, скрываются из сайта/Sheets;
     строки, на которые ссылаются Telegram-анонсы, сохраняются как tombstone.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path


def main() -> None:
    # Keep a direct VOD-sync invocation separate from the long-running bot on
    # Windows; both processes otherwise try to rotate the same open file.
    os.environ.setdefault("BOT_LOG_FILE", "sync_vods.log")

    _ROOT = Path(__file__).resolve().parents[2]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))

    _LOG_FMT = "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s"
    logging.basicConfig(level=logging.INFO, format=_LOG_FMT, handlers=[logging.StreamHandler()])
    from services.vod_archive import run

    asyncio.run(run())


if __name__ == "__main__":
    main()
