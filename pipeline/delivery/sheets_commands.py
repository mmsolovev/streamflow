"""Export the command catalog visible to an anonymous site visitor."""

from backend.repositories.bot_commands import get_bot_command_detail, list_bot_commands
from config.settings import COMMANDS_SHEET_NAME
from database.db import AsyncSessionLocal
from pipeline.delivery.sheets_catalog import publish_catalog


async def sync_commands() -> None:
    rows = []
    async with AsyncSessionLocal() as session:
        offset = 0
        while True:
            items, total, _, _ = await list_bot_commands(session, limit=500, offset=offset)
            for item in items:
                command = await get_bot_command_detail(session, command_name=item["name"], actor=None)
                if command is None:
                    continue
                bot_name = command["bot_name"]
                rows.append([
                    f'!{command["name"]}',
                    "mishgan_sol" if bot_name == "self" else bot_name,
                    command["description"],
                    ", ".join(f"!{alias}" for alias in command["aliases"]),
                    "\n".join(command["examples"]),
                ])

            offset += len(items)
            if not items or offset >= total:
                break

    publish_catalog(
        COMMANDS_SHEET_NAME,
        ("КОМАНДА", "БОТ", "ОПИСАНИЕ", "АЛИАСЫ", "ПРИМЕРЫ"),
        rows, colors=("#a970ff", "#18171f", "#24212e"),
        column_spans=(1, 1, 1, 3, 6),
        # Transfer 70 px from the examples area to the bot column.
        column_widths=((1, 150), (8, 80)),
        banner_link_font_size=10,
    )

