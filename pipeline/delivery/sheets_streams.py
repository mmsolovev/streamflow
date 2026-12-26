from __future__ import annotations

"""
Google Sheets delivery: Streams worksheet sync.
"""

from database.db import AsyncSessionLocal
from database.models import (
    Game, Stream, StreamGame, UserProfile, StreamRecording, Tag, stream_tags, streamers_on_stream,
)
from config.settings import STREAMS_SHEET_NAME
from pipeline.delivery.sheets_utils import build_hyperlink_formula, open_spreadsheet, replace_table_rows
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by

from utils.time_utils import utc_to_tracker


def _stream_query():
    # Aggregate each collection before joining. A stream may have several
    # participants, categories and recordings at the same time.
    games = (
        select(StreamGame.stream_id, func.string_agg(
            Game.name, aggregate_order_by(" -> ", StreamGame.position, StreamGame.id)
        ).label("games"))
        .join(Game, Game.id == StreamGame.game_id)
        .group_by(StreamGame.stream_id).subquery()
    )
    members = streamers_on_stream.c
    participants = (
        select(members.stream_id, func.string_agg(
            UserProfile.display_name, aggregate_order_by(" ", members.streamer_id)
        ).label("participants"))
        .join(UserProfile, UserProfile.user_id == members.streamer_id)
        .where(UserProfile.is_current.is_(True), UserProfile.display_name != "")
        .group_by(members.stream_id).subquery()
    )
    tags = (
        select(stream_tags.c.stream_id, func.string_agg(
            func.coalesce(func.nullif(Tag.abbreviation, ""), Tag.name), aggregate_order_by(", ", Tag.name)
        ).label("tags"))
        .join(Tag, Tag.id == stream_tags.c.tag_id)
        .where(Tag.tag_type.in_(("genre", "stream")))
        .group_by(stream_tags.c.stream_id).subquery()
    )
    recordings = (
        select(StreamRecording.stream_id, StreamRecording.url)
        .where(StreamRecording.source == "twitch", StreamRecording.is_available.is_(True))
        .distinct(StreamRecording.stream_id)
        .order_by(StreamRecording.stream_id, StreamRecording.recorded_at.asc().nulls_last(), StreamRecording.id)
        .subquery()
    )
    return (
        select(Stream.started_at, Stream.title, Stream.duration_minutes, games.c.games,
               participants.c.participants, tags.c.tags, recordings.c.url)
        .select_from(Stream)
        .outerjoin(games, games.c.stream_id == Stream.id)
        .outerjoin(participants, participants.c.stream_id == Stream.id)
        .outerjoin(tags, tags.c.stream_id == Stream.id)
        .outerjoin(recordings, recordings.c.stream_id == Stream.id)
        .order_by(Stream.started_at.desc(), Stream.id.desc())
    )


def _build_stream_row(stream) -> list:
    started_at = utc_to_tracker(stream.started_at)
    return [
        started_at.strftime("%d.%m.%Y\n%H:%M") if started_at else "",
        round(stream.duration_minutes / 60, 1) if stream.duration_minutes is not None else "",
        stream.title or "",
        stream.games or "",
        build_hyperlink_formula(stream.url, "Twitch") if stream.url else "",
        "", "", "", "", "",
        stream.tags or "",
        stream.participants or "",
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


async def sync_streams(*, spreadsheet=None) -> None:
    if spreadsheet is None:
        spreadsheet = open_spreadsheet()
    sheet = spreadsheet.worksheet(STREAMS_SHEET_NAME)

    async with AsyncSessionLocal() as session:
        rows = [_build_stream_row(row) for row in await session.execute(_stream_query())]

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
