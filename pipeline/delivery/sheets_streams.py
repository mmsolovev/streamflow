from __future__ import annotations

"""
Google Sheets delivery: Streams worksheet sync.
"""

from database.db import AsyncSessionLocal
from database.models import (
    Stream, StreamGame, User, UserProfile, StreamRecording, Tag, stream_tags, streamers_on_stream,
)
from config.settings import SPREADSHEET_NAME, STREAMS_SHEET_NAME
from pipeline.delivery.sheets_utils import build_hyperlink_formula, get_client, replace_table_rows
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from utils.time_utils import utc_to_tracker


def _stream_display_date(stream: Stream) -> str:
    """Время в таблице — по часовому поясу канала, а не UTC."""
    started_at = utc_to_tracker(stream.started_at)
    return started_at.strftime("%d.%m.%Y\n%H:%M") if started_at else ""


async def _build_stream_row(session: AsyncSession, stream: Stream) -> list:
    stream_games = [sg.game for sg in stream.stream_games if sg.game]
    games = " -> ".join(game.name for game in stream_games)

    result = await session.execute(
        select(UserProfile.display_name)
        .join(User, User.id == UserProfile.user_id)
        .join(streamers_on_stream, streamers_on_stream.c.streamer_id == User.id)
        .where(
            streamers_on_stream.c.stream_id == stream.id,
            UserProfile.is_current.is_(True),
        )
    )
    participant_names = [row[0] for row in result.all() if row[0]]
    participants = " ".join(participant_names)

    tags_result = await session.execute(
        select(Tag.abbreviation, Tag.name)
        .join(stream_tags, stream_tags.c.tag_id == Tag.id)
        .where(stream_tags.c.stream_id == stream.id, Tag.tag_type.in_(["genre", "stream"]))
        .order_by(Tag.name)
    )
    tag_names = [abbreviation or name for abbreviation, name in tags_result.all() if abbreviation or name]
    stream_tag_values = [", ".join(tag_names)] if tag_names else []

    vod_result = await session.execute(
        select(StreamRecording.url)
        .where(
            StreamRecording.stream_id == stream.id,
            StreamRecording.source == "twitch",
            StreamRecording.is_available.is_(True),
        )
        .limit(1)
    )
    vod_url = vod_result.scalar_one_or_none()

    duration = round(stream.duration_minutes / 60, 1) if stream.duration_minutes is not None else ""

    return [
        _stream_display_date(stream),
        duration,
        stream.title or "",
        games,
        build_hyperlink_formula(vod_url, "Twitch") if vod_url else "",
        "",
        "",
        "",
        "",
        "",
        ", ".join(stream_tag_values),
        participants,
    ]


def _format_streams_sheet(sheet, row_count: int) -> None:
    if row_count <= 0:
        return

    start_row = 9
    end_row = start_row + row_count - 1

    sheet.format(
        f"A{start_row}:L{end_row}",
        {
            "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE",
            "textFormat": {
                "fontFamily": "Montserrat",
                "fontSize": 14,
                "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255},
            },
        },
    )

    sheet.format(
        f"A{start_row}:A{end_row}",
        {"horizontalAlignment": "CENTER", "verticalAlignment": "MIDDLE"},
    )

    sheet.format(
        f"B{start_row}:B{end_row}",
        {
            "numberFormat": {"type": "NUMBER", "pattern": "0.0"},
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
        },
    )

    sheet.format(
        f"K{start_row}:K{end_row}",
        {
            "textFormat": {
                "fontFamily": "Montserrat",
                "fontSize": 10,
                "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255},
            }
        },
    )

    sheet.format(
        f"E{start_row}:J{end_row}",
        {
            "hyperlinkDisplayType": "LINKED",
            "textFormat": {
                "fontFamily": "Orbitron",
                "fontSize": 14,
                "bold": True,
                "foregroundColor": {"red": 153 / 255, "green": 76 / 255, "blue": 255 / 255},
            },
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
        },
    )


async def sync_streams() -> None:
    client = get_client()
    sheet = client.open(SPREADSHEET_NAME).worksheet(STREAMS_SHEET_NAME)

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Stream)
            .options(selectinload(Stream.stream_games).selectinload(StreamGame.game))
            .order_by(Stream.started_at.desc())
        )
        streams = result.scalars().unique().all()
        rows = [await _build_stream_row(session, stream) for stream in streams]

    recording_header = {
        "sheetId": sheet.id, "startRowIndex": 7, "endRowIndex": 8,
        "startColumnIndex": 4, "endColumnIndex": 10,
    }
    replace_table_rows(
        sheet, rows, width=12, formula_columns=(4,), hyperlink_columns=(4,),
        merge_columns=(4, 10), format_rows=_format_streams_sheet,
        layout=(
            {"unmergeCells": {"range": recording_header}},
            {"updateCells": {
                "range": dict(recording_header, startColumnIndex=5),
                "fields": "userEnteredValue,textFormatRuns",
            }},
            {"mergeCells": {"range": recording_header, "mergeType": "MERGE_ALL"}},
        ),
    )

    print(f"Streams synced: {len(rows)}")


sync_streams_safe = sync_streams

__all__ = ["sync_streams", "sync_streams_safe"]
