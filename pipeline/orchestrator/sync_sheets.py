import os

# ETL commands can run while the Twitch bot is active.  On Windows a second
# process cannot rotate the bot's open log file, so keep this process isolated
# from the bot logger unless the caller explicitly selected a log file.
os.environ.setdefault("BOT_LOG_FILE", "sync_sheets.log")

from pipeline.delivery.sheets_commands import sync_commands
from pipeline.delivery.sheets_games import sync_games
from pipeline.delivery.sheets_movies import sync_movies
from pipeline.delivery.sheets_recommendations import sync_recommendations_safe
from pipeline.delivery.sheets_releases import sync_releases_safe
from pipeline.delivery.sheets_streams import sync_streams
from pipeline.delivery.sheets_utils import open_spreadsheet, sheets_publish_slot


async def run_all_sheets_sync():
    """Publish all six PostgreSQL views to Google Sheets."""
    async with sheets_publish_slot() as acquired:
        if not acquired:
            raise RuntimeError("Another Sheets publication is running")
        await _publish_all_sheets()


async def _publish_all_sheets():
    print("Starting Google Sheets synchronization...")
    errors = []
    spreadsheet = open_spreadsheet()
    for sync in (
        sync_streams, sync_games, sync_releases_safe, sync_recommendations_safe,
        sync_movies, sync_commands,
    ):
        try:
            await sync(spreadsheet=spreadsheet)
        except Exception as exc:
            exc.add_note(f"Exporter: {sync.__name__}")
            errors.append(exc)

    if errors:
        raise ExceptionGroup("Google Sheets synchronization failed", errors)
    print("Google Sheets synchronization completed.")


if __name__ == "__main__":
    import asyncio

    asyncio.run(run_all_sheets_sync())
