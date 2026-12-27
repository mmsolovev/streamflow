"""Exercise SQL and actual Sheets request construction without Google credentials."""
from contextlib import nullcontext
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest
from gspread.exceptions import WorksheetNotFound

from database.models import BotCommand, GameStats, Movie, Stream, StreamGame, User
from pipeline.delivery import (
    sheets_utils, sheets_commands, sheets_games, sheets_movies, sheets_recommendations,
    sheets_releases, sheets_streams,
)
from pipeline.load import load_recommendations as rec


@pytest.fixture
async def spreadsheet(pg_session, monkeypatch):
    client = Mock()
    book = client.open.return_value
    sheet = Mock(id=12, row_count=1000, spreadsheet=book)
    book.worksheet.return_value = sheet
    book.fetch_sheet_metadata.return_value = {"sheets": [{
        "properties": {"sheetId": 12}, "basicFilter": {"range": {}},
        "bandedRanges": [{"bandedRangeId": 7}],
    }]}
    host = User(twitch_user_id="42")
    pg_session.add(host)
    await pg_session.flush()
    monkeypatch.setattr(sheets_utils, "get_client", lambda: client)
    monkeypatch.setattr(sheets_utils, "async_engine", pg_session.bind.engine)
    for module in (sheets_commands, sheets_movies, sheets_games, sheets_releases,
                   sheets_recommendations, sheets_streams):
        monkeypatch.setattr(module, "AsyncSessionLocal", lambda: nullcontext(pg_session))
    for module in (sheets_games, sheets_releases):
        monkeypatch.setattr(module, "resolve_primary_streamer_id", AsyncMock(return_value=host.id))
    return book


async def test_full_sync_opens_sheet_once(spreadsheet, monkeypatch):
    from pipeline.orchestrator.sync_sheets import run_all_sheets_sync

    client = sheets_utils.get_client()
    factory = Mock(return_value=client)
    monkeypatch.setattr(sheets_utils, "get_client", factory)
    await run_all_sheets_sync()
    factory.assert_called_once_with()
    client.open.assert_called_once()
    assert spreadsheet.worksheet.call_count == 6


def table(book):
    requests = [r for batch in book.batch_update.call_args_list for r in batch.args[0]["requests"]]
    data, = [r["updateCells"] for r in requests if "updateCells" in r
             and {"rows", "range"} <= r["updateCells"].keys()]
    assert data["range"]["endRowIndex"] == 1000
    return [[cell.get("userEnteredValue", {}) for cell in row["values"]] for row in data["rows"]]


async def test_commands_export_only_public_active(pg_session, spreadsheet):
    pg_session.add_all([
        BotCommand(name="public", description="=literal", examples=["!public 1", "!public 2"]),
        BotCommand(name="private", description="staff", access_level="admin"),
        BotCommand(name="inactive", description="inactive", is_active=False),
        BotCommand(name="hidden", description="hidden", is_visible=False),
    ])
    await pg_session.commit()
    await sheets_commands.sync_commands()
    header, command = table(spreadsheet)
    assert len(header) == len(command) == 12
    assert command[:3] == [{"stringValue": "!public"}, {"stringValue": "mishgan_sol"},
                           {"stringValue": "=literal"}]
    assert command[6] == {"stringValue": "!public 1\n!public 2"}
    requests = spreadsheet.batch_update.call_args.args[0]["requests"]
    assert any("clearBasicFilter" in r for r in requests)
    assert any("updateBanding" in r for r in requests)


async def test_movies_create_from_template(pg_session, spreadsheet):
    pg_session.add(Movie(title="Test film", viewed_at=datetime(2026, 4, 1), year=2025))
    await pg_session.commit()
    spreadsheet.worksheet.side_effect = [WorksheetNotFound(), Mock(id=1)]
    spreadsheet.duplicate_sheet.return_value = Mock(id=12, row_count=1000, spreadsheet=spreadsheet)
    spreadsheet.fetch_sheet_metadata.return_value = {"sheets": [{"properties": {"sheetId": 12}}]}
    await sheets_movies.sync_movies()
    spreadsheet.duplicate_sheet.assert_called_once_with(1, new_sheet_name=sheets_movies.MOVIES_SHEET_NAME)
    _, movie = table(spreadsheet)
    assert movie[1] == {"stringValue": "Test film"}
    assert movie[3] == {"numberValue": 2025}
    assert any("addBanding" in r for r in spreadsheet.batch_update.call_args.args[0]["requests"])


@pytest.mark.parametrize("publish,title", [
    (sheets_recommendations.sync_recommendations_safe, "Available"),
    (sheets_releases.sync_releases_safe, "Upcoming"),
])
async def test_release_boundary(pg_session, spreadsheet, publish, title):
    for name, year in [("Available", 2020), ("Upcoming", 2099)]:
        game = await rec.create_game_with_igdb(pg_session, name=name, release_date=datetime(year, 1, 1))
        await rec.add_recommendation(pg_session, game, "viewer")
    await pg_session.commit()
    await publish()
    row, = table(spreadsheet)
    assert {"stringValue": title} in row


@pytest.mark.parametrize("publish", [sheets_games.sync_games, sheets_streams.sync_streams])
async def test_game_and_stream_exports(pg_session, spreadsheet, publish):
    game = await rec.create_game(pg_session, "Inside")
    stream = Stream(title="Live", started_at=datetime(2026, 1, 1), duration_minutes=90)
    pg_session.add(stream)
    await pg_session.flush()
    pg_session.add_all([
        StreamGame(stream_id=stream.id, game_id=game.id, position=0),
        GameStats(game_id=game.id, streams_count=1, duration_minutes=90, synced_at=stream.started_at),
    ])
    await pg_session.commit()
    await publish()
    row, = table(spreadsheet)
    assert {"stringValue": "Inside"} in row


async def test_commands_retry_and_clear_stale_tail(pg_session, spreadsheet):
    commands = [BotCommand(name=name, description="old") for name in ("first", "second")]
    pg_session.add_all(commands)
    await pg_session.commit()
    spreadsheet.batch_update.side_effect = [TimeoutError("no response"), None]
    with pytest.raises(TimeoutError, match="no response"):
        await sheets_commands.sync_commands()
    failed = spreadsheet.batch_update.call_args
    await sheets_commands.sync_commands()
    assert spreadsheet.batch_update.call_args == failed
    assert len(table_from_last_batch(spreadsheet)) == 3

    spreadsheet.batch_update.side_effect = None
    for index, command in enumerate(commands):
        command.is_active = False
        await pg_session.commit()
        await sheets_commands.sync_commands()
        rows = table_from_last_batch(spreadsheet)
        assert len(rows) == 2 - index
        if index == 0:
            assert rows[1]["values"][0]["userEnteredValue"] == {"stringValue": "!second"}


def table_from_last_batch(book):
    requests = book.batch_update.call_args.args[0]["requests"]
    data, = [item["updateCells"] for item in requests
             if {"rows", "range"} <= item.get("updateCells", {}).keys()]
    # The range covers old rows even when only the header remains.
    assert data["range"] == {"sheetId": 12, "startRowIndex": 7, "endRowIndex": 1000,
                             "startColumnIndex": 0, "endColumnIndex": 12}
    assert data["fields"] == "userEnteredValue,textFormatRuns"
    return data["rows"]
