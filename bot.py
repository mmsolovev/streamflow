import asyncio
import os
from pathlib import Path

from core.bot import Bot
from services.bot_token_store import exclusive_bot_store
from services.token_service import ensure_valid_token
from utils.logger import configure_logging

def main():
    configure_logging()
    with exclusive_bot_store():
        marker = os.getenv("BOT_READY_FILE")
        if marker:
            Path(marker).unlink(missing_ok=True)
        asyncio.run(ensure_valid_token())
        asyncio.set_event_loop(asyncio.new_event_loop())
        bot = Bot()
        bot.run(load_tokens=False, save_tokens=False)


if __name__ == "__main__":
    main()
