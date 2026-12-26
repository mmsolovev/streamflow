from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from utils.time_utils import utc_now_naive
from pipeline.delivery import (
    sheets_games,
    sheets_header,
    sheets_movies,
    sheets_recommendations,
    sheets_releases,
    sheets_streams,
    sheets_utils,
)


class FakeResult:
    def __init__(self, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results):
        self.results = iter(results)
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)


class FakeSpreadsheet:
    def __init__(self):
        self.calls = []
        self.sheets = {}

    def worksheet(self, name):
        if name not in self.sheets:
            raise KeyError(name)
        return self.sheets[name]

    def add_worksheet(self, **kwargs):
        sheet = FakeSheet(self)
        self.sheets[kwargs["title"]] = sheet
        self.calls.append(("add_worksheet", kwargs))
        return sheet

    def batch_update(self, body):
        self.calls.append(("batch_update", body))


class FakeSheet:
    id = 42

    def __init__(self, spreadsheet=None):
        self.spreadsheet = spreadsheet or FakeSpreadsheet()
        self.calls = []

    def clear(self):
        self.calls.append(("clear",))

    def update(self, *args, **kwargs):
        self.calls.append(("update", args, kwargs))

    def format(self, *args, **kwargs):
        self.calls.append(("format", args, kwargs))

    def batch_clear(self, *args, **kwargs):
        self.calls.append(("batch_clear", args, kwargs))

    def merge_cells(self, *args, **kwargs):
        self.calls.append(("merge_cells", args, kwargs))

    def resize(self, **kwargs):
        self.calls.append(("resize", kwargs))

    def freeze(self, **kwargs):
        self.calls.append(("freeze", kwargs))


def test_sheets_utils_formats_dates_hyperlinks_and_comparable_rows():
    value = datetime(2026, 3, 5, 9, 7)
    assert sheets_utils.format_dt(value) == "2026-03-05"
    assert sheets_utils.format_dt(value, with_time=True) == "2026-03-05 09:07"
    assert sheets_utils.format_dt(None) == ""
    assert sheets_utils.build_hyperlink_formula(None) == ""
    assert sheets_utils.build_hyperlink_formula(
        ' https://example.test/a\u200b\n"b" ', 'Steam"'
    ) == '=HYPERLINK("https://example.test/ab"; "Steam")'
    assert sheets_utils.format_rating_value(" 90 | extra ") == "90"
    assert sheets_utils.format_rating_value(None) == ""
    assert sheets_utils.comparable_row([True, False, 2], 5) == [
        "TRUE",
        "FALSE",
        "2",
        "",
        "",
    ]


def test_sheets_utils_upload_creates_missing_sheet_and_sends_one_batch(monkeypatch):
    spreadsheet = FakeSpreadsheet()
    client = SimpleNamespace(open=lambda _name: spreadsheet)
    monkeypatch.setattr(sheets_utils, "get_client", lambda: client)

    sheets_utils.upload_table(
        sheet_name="Games",
        headers=["Name"],
        rows=[["Hades"]],
        spreadsheet_name="Test spreadsheet",
    )

    sheet = spreadsheet.sheets["Games"]
    assert ("clear",) in sheet.calls
    update = next(call for call in sheet.calls if call[0] == "update")
    assert update[1] == ("A1", [["Name"], ["Hades"]])
    assert any(call[0] == "format" for call in sheet.calls)


def test_games_row_builder_formulas_and_dataset_ordering():
    recent = datetime(2026, 4, 1)
    rows = [
        {"name": "Long", "duration_minutes": 900, "last_stream": datetime(2026, 2, 1)},
        {"name": "Recent", "duration_minutes": 100, "last_stream": recent},
        {"name": "Middle", "duration_minutes": 500, "last_stream": None},
    ]
    ordered = sheets_games._build_games_dataset(rows)

    assert [row["name"] for row in ordered] == ["Recent", "Long", "Middle"]
    assert [row["rank"] for row in ordered] == [3, 1, 2]
    data = {
        "name": "Game",
        "last_stream": recent,
        "streams_count": 3,
        "rank": 2,
        "duration_minutes": 90,
        "hltb_all_styles": 12,
        "steam_url": "https://store.steampowered.com/app/7",
        "liked": True,
        "completed": False,
        "tags": "PC | RPG",
    }

    row = sheets_games._build_game_row(data)
    final = sheets_games._finalize_game_row_formulas([row])

    assert row[1:6] == [3, "Game", 2, 1.5, 12]
    assert row[6].startswith("=HYPERLINK")
    assert final[0][8] == '=IF(H9=TRUE;"❤️";"")'
    assert final[0][10] == '=IF(J9=TRUE;"✅";"")'


def test_games_format_applies_validation_only_when_rows_exist():
    sheet = FakeSheet()
    sheets_games._format_games_sheet(sheet, 0)
    assert sheet.calls == []

    sheets_games._format_games_sheet(sheet, 2)

    updates = [call for call in sheet.spreadsheet.calls if call[0] == "batch_update"]
    assert len(updates) == 1
    requests = updates[0][1]["requests"]
    assert len(requests) == 2
    assert {request["setDataValidation"]["range"]["startColumnIndex"] for request in requests} == {7, 9}
    assert any(call[1][0] == "A9:L10" for call in sheet.calls if call[0] == "format")


def test_release_rows_format_date_delta_tags_and_recommenders():
    now = utc_now_naive()
    future = now + timedelta(days=4)
    data = {
        "name": "Upcoming",
        "release_date": future,
        "description_ru": "Desc",
        "steam_url": None,
        "streamer_interested": True,
        "platforms_text": "PC",
        "genres_text": "RPG",
        "recommenders": [
            {"user_login": "tabula", "display_name": "Mishgan"},
            {"user_login": "viewer", "display_name": "Viewer"},
        ],
    }

    row = sheets_releases._build_release_row(data)

    assert row[0] == future.strftime("%d.%m.%Y\n%H:%M")
    assert row[1] == "4 д."
    assert row[2:6] == ["Upcoming", "Desc", "", True]
    assert row[10] == "PC | RPG"
    assert row[11] == "Tabula, Viewer"
    assert sheets_releases._format_release_value(None) == ""
    assert sheets_releases._format_release_delta(None) == ""


def test_release_format_applies_validation_to_interested_column():
    sheet = FakeSheet()
    sheets_releases._format_releases_sheet(sheet, 0)
    assert not sheet.calls

    sheets_releases._format_releases_sheet(sheet, 2)

    request_call = next(call for call in sheet.spreadsheet.calls if call[0] == "batch_update")
    requests = request_call[1]["requests"]
    validation = requests[0]["setDataValidation"]
    assert validation["range"]["startColumnIndex"] == 5
    assert validation["range"]["endRowIndex"] == 10
    assert validation["rule"]["condition"]["type"] == "BOOLEAN"
    assert any(call[0] == "format" for call in sheet.calls)


@pytest.mark.asyncio
async def test_stream_row_builder_maps_games_participants_genres_vod_and_duration():
    game_a = SimpleNamespace(id=1, name="Just Chatting")
    game_b = SimpleNamespace(id=2, name="Hades")
    stream = SimpleNamespace(
        id=7,
        started_at=datetime(2026, 4, 1, 12),
        title="IRL stream",
        duration_minutes=90,
        stream_games=[
            SimpleNamespace(game=game_a),
            SimpleNamespace(game=game_b),
            SimpleNamespace(game=None),
        ],
    )
    session = FakeSession(
        [
            FakeResult(rows=[("Alice",), (None,), ("Bob",)]),
            FakeResult(rows=[("RPG", "Role-playing"), ("Кооп", "Кооп"), ("IRL", "IRL")]),
            FakeResult(scalar="https://twitch.tv/videos/7"),
        ]
    )

    row = await sheets_streams._build_stream_row(session, stream)

    assert row[1] == 1.5
    assert row[2] == "IRL stream"
    assert row[3] == "Just Chatting -> Hades"
    assert row[4] == '=HYPERLINK("https://twitch.tv/videos/7"; "Twitch")'
    assert row[5:10] == [""] * 5
    assert row[10] == "RPG, Кооп, IRL"
    assert row[11] == "Alice Bob"


def test_stream_formatter_formats_data_rows():
    sheet = FakeSheet()
    sheets_streams._format_streams_sheet(sheet, 0)
    assert not sheet.calls
    sheets_streams._format_streams_sheet(sheet, 1)
    assert any(call[0] == "format" for call in sheet.calls)


def test_recommendation_row_builder_and_formatter():
    row = sheets_recommendations._build_recommendation_row(
        {
            "release_date": datetime(2026, 5, 2),
            "votes_count": 5,
            "name": "Game",
            "steam_url": "https://store.steampowered.com/app/1",
            "igdb_score": "89 | hidden",
            "platforms_text": "PC",
            "genres_text": "Action",
            "recommenders": [{"user_login": "twitch"}, {"user_login": "viewer", "display_name": "Viewer"}],
        }
    )

    assert row == [
        "02.05.2026",
        5,
        "Game",
        '=HYPERLINK("https://store.steampowered.com/app/1"; "Steam")',
        "89",
        "PC | Action",
        "",
        "",
        "Twitch, Viewer",
    ]
    sheet = FakeSheet()
    sheets_recommendations._format_recommendations_sheet(sheet, 0)
    assert not sheet.calls
    sheets_recommendations._format_recommendations_sheet(sheet, 1)
    assert any(call[0] == "format" for call in sheet.calls)


def test_header_builder_sets_title_socials_and_freeze():
    sheet = FakeSheet()

    sheets_header.build_header(sheet)

    assert ("batch_clear", (["A1:N8"],), {}) in sheet.calls
    updates = [call for call in sheet.calls if call[0] == "update"]
    assert ("D1", [["Tabula"]]) == updates[0][1][:2]
    assert any(call[0] == "merge_cells" and call[1][0] == "A1:C7" for call in sheet.calls)
    assert ("freeze", {"rows": 7}) in sheet.calls
    assert any(call[0] == "batch_update" for call in sheet.spreadsheet.calls)


def test_movie_and_episode_use_one_bilingual_title_and_boosty_links():
    movie = SimpleNamespace(
        viewed_at=datetime(2026, 11, 7),
        kind="movie",
        title="Отель «Гранд Будапешт»",
        original_title="The Grand Budapest Hotel",
        year=2014,
        kinopoisk_rating=8,
        imdb_rating=8.1,
        recordings=[SimpleNamespace(id=1, url="https://boosty.to/tabula/posts/one")],
        tags=[SimpleNamespace(name="Фильм")],
    )
    row = sheets_movies._movie_row(movie)
    assert row[1] == "Отель «Гранд Будапешт» (The Grand Budapest Hotel)"
    assert row[-2] == '=HYPERLINK("https://boosty.to/tabula/posts/one"; "Boosty")'
    assert row[-1] == "Фильм"

    episode = SimpleNamespace(
        **{**vars(movie), "kind": "series", "title": "Пилот", "original_title": "Pilot"},
        series_title="Остаться в живых", series_original_title="Lost",
        season_number=1, episode_number=2,
    )
    assert sheets_movies._movie_row(episode)[1] == (
        "Остаться в живых (Lost)\nS01E02 Пилот (Pilot)"
    )
    episode.title = episode.series_title
    episode.original_title = episode.series_original_title
    episode.season_number = episode.episode_number = None
    assert sheets_movies._movie_row(episode)[1] == "Остаться в живых (Lost)"
