"""Export the command catalog visible to an anonymous site visitor."""

from backend.repositories.bot_commands import public_command_catalog
from config.settings import COMMANDS_SHEET_NAME
from database.db import AsyncSessionLocal
from pipeline.delivery.sheets_catalog import publish_catalog


async def sync_commands(*, spreadsheet=None) -> None:
    async with AsyncSessionLocal() as session:
        commands = await public_command_catalog(session)
    rows = [
        [
            f'!{command["name"]}',
            "mishgan_sol" if command["bot_name"] == "self" else command["bot_name"],
            command["description"],
            ", ".join(f"!{alias}" for alias in command["aliases"]),
            "\n".join(command["examples"]),
        ]
        for command in commands
    ]

    publish_catalog(
        COMMANDS_SHEET_NAME,
        ("КОМАНДА", "БОТ", "ОПИСАНИЕ", "АЛИАСЫ", "ПРИМЕРЫ"),
        rows, spreadsheet=spreadsheet, colors=("#a970ff", "#18171f", "#24212e"),
        column_spans=(1, 1, 1, 3, 6),
        # Transfer 70 px from the examples area to the bot column.
        column_widths=((1, 150), (8, 80)),
        banner_link_font_size=10,
    )

