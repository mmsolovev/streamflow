from __future__ import annotations

import asyncio
from dataclasses import replace
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import aiohttp
import pytest

from pipeline.delivery.json_twitchtracker import write_streams_json
from pipeline.ingest import hltb_client, igdb_api, twitchtracker_parser

FIXTURES = Path(__file__).parent / "fixtures"


def test_twitchtracker_html_fixtures_parse_streams_games_and_stream_page():
    streams = twitchtracker_parser.parse_stream_file(
        path=FIXTURES / "twitchtracker_streams_sample.html"
    )
    games = twitchtracker_parser.parse_game_file(
        path=FIXTURES / "twitchtracker_games_sample.html"
    )
    page = twitchtracker_parser.parse_stream_page_html(
        FIXTURES / "twitchtracker_stream_page_sample.html"
    )

    assert len(streams) == 1
    assert streams[0].duration_hours == 2.5
    assert streams[0].avg_viewers == 1200
    assert streams[0].games == ["Hades II", "Just Chatting"]
    assert len(games) == 1
    assert games[0].hours_streamed == 125.5
    assert games[0].rank == 1
    assert page is not None
    assert page.duration_minutes == 145
    assert page.avg_viewers == 2800
    assert page.peak_viewers == 6450
    assert page.followers_gained == 1200
    assert page.title_changes[0].title == "Hades II challenge"
    assert page.games[0] == twitchtracker_parser.StreamGameEntry(
        name="Hades II",
        twitch_game_id="12345",
        avg_viewers=2700,
        peak_viewers=6400,
        duration_minutes=145,
        followers_gained=1100,
    )


def test_twitchtracker_parser_handles_broken_and_empty_sections():
    assert twitchtracker_parser.parse_stream_file(
        path=FIXTURES / "twitchtracker_broken_stream.html"
    ) == []
    assert twitchtracker_parser.parse_stream_page_html(
        FIXTURES / "twitchtracker_broken_stream.html"
    ) is None

    empty_html = FIXTURES / "empty_twitchtracker.html"
    empty_html.write_text("<html><body><p>empty</p></body></html>", encoding="utf-8")
    try:
        assert twitchtracker_parser.parse_stream_file(path=empty_html) == []
        assert twitchtracker_parser.parse_game_file(path=empty_html) == []
        assert twitchtracker_parser.parse_stream_page_html(empty_html) is None
    finally:
        empty_html.unlink(missing_ok=True)


def test_twitchtracker_stream_page_rejects_concatenated_page_fixture(tmp_path):
    sample = (FIXTURES / "twitchtracker_stream_page_sample.html").read_text(
        encoding="utf-8"
    )
    concatenated = tmp_path / "several_streams.html"
    concatenated.write_text(sample + sample, encoding="utf-8")

    with pytest.raises(ValueError, match="several stream blocks"):
        twitchtracker_parser.parse_stream_page_html(concatenated)


def test_tracker_incomplete_html_keeps_zero_distinct_from_missing(tmp_path):
    path = tmp_path / "streams.html"
    path.write_text(
        '<table id="streams"><tr><td>01/Jan/2026 23:30</td><td></td><td>0</td>'
        '<td>5</td><td></td><td>0</td><td></td><td></td></tr></table>', encoding="utf8",
    )
    [row] = twitchtracker_parser.parse_stream_file(path=path)
    assert (row.duration_hours, row.avg_viewers, row.max_viewers, row.followers, row.views) == (
        None, 0, 5, None, 0,
    )
    archive = tmp_path / "streams.json"
    write_streams_json(archive, [row])
    assert twitchtracker_parser.load_streams_json(archive) == [row]
    original = replace(row, title="Manual", games=["Portal"], followers=2, duration_hours=1.5, views=44)
    write_streams_json(archive, [original])
    write_streams_json(archive, [row], merge_existing=True)
    assert twitchtracker_parser.load_streams_json(archive) == [replace(original, views=0)]


def test_twitchtracker_numeric_helpers_parse_formatted_values_and_reject_bad_dates():
    assert twitchtracker_parser.clean_int("1,234") == 1234
    assert twitchtracker_parser.clean_float("1,234.5") == 1234.5
    assert twitchtracker_parser.clean_duration_hours("2.5 hrs") == 2.5
    assert twitchtracker_parser._parse_duration_to_minutes("2h 25m") == 145
    assert twitchtracker_parser._parse_duration_to_minutes("45m") == 45
    assert twitchtracker_parser._parse_k_number("2.8K") == 2800
    assert twitchtracker_parser._parse_stream_page_date("broken") is None
    assert twitchtracker_parser._parse_stream_timestamp(
        "Thu, Dec 31, 23:30", reference_date=datetime(2026, 1, 1)
    ).year == 2025


class _Rate:
    def __init__(self):
        self.acquire = AsyncMock()


class _Gate:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class _Response:
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self):
        return self.payload

    async def read(self):
        return b""


class _HttpSession:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def post(self, url, *, data, headers):
        self.calls.append((url, data, headers))
        value = next(self.responses)
        if isinstance(value, BaseException):
            class RaisesOnEnter:
                async def __aenter__(self):
                    raise value

                async def __aexit__(self, *_):
                    return False

            return RaisesOnEnter()
        return value


def _igdb_state():
    return SimpleNamespace(rate=_Rate(), inflight=_Gate())


@pytest.mark.asyncio
async def test_igdb_query_refreshes_expired_token_then_returns_dict_rows(monkeypatch):
    session = _HttpSession(
        [_Response(401, None), _Response(200, [{"id": 1}, "ignored", {"id": 2}])]
    )
    auth = AsyncMock(side_effect=[{"token": "old"}, {"token": "new"}])
    monkeypatch.setattr(igdb_api, "build_igdb_auth_headers", auth)

    result = await igdb_api._igdb_query(_igdb_state(), session, "fields id;")

    assert result == [{"id": 1}, {"id": 2}]
    assert len(session.calls) == 2
    assert session.calls[0][1] == b"fields id;"
    assert session.calls[1][2] == {"token": "new"}
    auth.assert_has_awaits([call(), call(force_refresh=True, rejected=None)])


@pytest.mark.asyncio
async def test_igdb_query_retries_rate_limit_and_handles_non_list_json(monkeypatch):
    session = _HttpSession([_Response(429, None), _Response(200, {"unexpected": True})])
    monkeypatch.setattr(igdb_api, "build_igdb_auth_headers", AsyncMock(return_value={}))
    sleep = AsyncMock()
    monkeypatch.setattr(igdb_api.asyncio, "sleep", sleep)

    result = await igdb_api._igdb_query(_igdb_state(), session, "query")

    assert result is None
    assert len(session.calls) == 2
    sleep.assert_awaited_once()


@pytest.mark.asyncio
async def test_igdb_query_retries_client_errors_without_leaking_exceptions(monkeypatch):
    session = _HttpSession([aiohttp.ClientError("offline")] * 5)
    monkeypatch.setattr(igdb_api, "build_igdb_auth_headers", AsyncMock(return_value={}))
    sleep = AsyncMock()
    monkeypatch.setattr(igdb_api.asyncio, "sleep", sleep)

    state = _igdb_state()
    assert await igdb_api._igdb_query(state, session, "query") is None
    assert len(session.calls) == 5
    assert state.rate.acquire.await_count == 5
    assert sleep.await_count == 4


class _ClientSession:
    def __init__(self, **_kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


def _payload(game_id=5, name="Hades", release_date=1_700_000_000):
    return {
        "id": game_id,
        "name": name,
        "summary": "  A full summary. ",
        "first_release_date": release_date,
        "total_rating": 91.2,
        "total_rating_count": 100,
        "genres": [{"name": "Action"}],
        "platforms": [{"name": "PC"}],
        "websites": [{"url": "https://store.steampowered.com/app/5"}],
        "cover": {"url": "//images.igdb.com/cover.jpg"},
    }


@pytest.mark.asyncio
async def test_igdb_metadata_fetch_normalizes_and_caches_payload(monkeypatch):
    monkeypatch.setattr(igdb_api.aiohttp, "ClientSession", _ClientSession)
    query = AsyncMock(return_value=[_payload()])
    monkeypatch.setattr(igdb_api, "_igdb_query", query)

    first = await igdb_api.fetch_recommendation_metadata("  Hades ")
    second = await igdb_api.fetch_recommendation_metadata("hades")

    assert first is second
    assert first.title == "Hades"
    assert first.description_short == "A full summary."
    assert first.release_precision == "day"
    assert first.steam_url == "https://store.steampowered.com/app/5"
    assert first.platforms_text == "PC"
    assert first.genres_text == "Action"
    assert first.cover_url == "https://images.igdb.com/cover.jpg"
    query.assert_awaited_once()


@pytest.mark.asyncio
async def test_igdb_metadata_fetch_short_circuits_empty_and_negative_caches(monkeypatch):
    monkeypatch.setattr(igdb_api.aiohttp, "ClientSession", _ClientSession)
    query = AsyncMock(return_value=[])
    monkeypatch.setattr(igdb_api, "_igdb_query", query)

    assert await igdb_api.fetch_recommendation_metadata("   ") is None
    assert await igdb_api.fetch_recommendation_metadata("unknown-stage5") is None
    assert await igdb_api.fetch_recommendation_metadata(" UNKNOWN-STAGE5 ") is None
    query.assert_awaited_once()


@pytest.mark.asyncio
async def test_igdb_candidate_search_and_lookup_by_id_or_slug(monkeypatch):
    monkeypatch.setattr(igdb_api.aiohttp, "ClientSession", _ClientSession)
    query = AsyncMock(side_effect=[[_payload()], [_payload(game_id=9)], [_payload(game_id=10)]])
    monkeypatch.setattr(igdb_api, "_igdb_query", query)

    candidates = await igdb_api.search_recommendation_candidates(" Hades ", limit=3)
    assert [candidate.source_game_id for candidate in candidates] == ["5"]
    assert await igdb_api.search_recommendation_candidates(" ", limit=3) == []

    assert await igdb_api.fetch_igdb_metadata_by_id("not numeric") is None
    by_id = await igdb_api.fetch_igdb_metadata_by_id("9")
    by_slug = await igdb_api.fetch_igdb_metadata_by_slug("hades-ii")
    assert by_id.source_game_id == "9"
    assert by_slug.source_game_id == "10"
    assert await igdb_api.fetch_igdb_metadata_by_slug("bad/slug") is None


@pytest.mark.asyncio
async def test_igdb_fetch_games_by_ids_and_upcoming_filters(monkeypatch):
    monkeypatch.setattr(igdb_api.aiohttp, "ClientSession", _ClientSession)
    assert await igdb_api.fetch_games_by_ids([]) == []

    now = datetime.now(timezone.utc)
    within_window = int((now + timedelta(days=5)).timestamp())
    expired = int((now - timedelta(days=5)).timestamp())
    too_far = int((now + timedelta(days=45)).timestamp())
    query = AsyncMock(
        side_effect=[
            [{"id": 1, "name": "Game"}],
            [
                _payload(game_id=1, name="Future", release_date=within_window),
                _payload(game_id=2, name="Old", release_date=expired),
                _payload(game_id=3, name="Far", release_date=too_far),
                {**_payload(game_id=4), "first_release_date": None},
                _payload(game_id=5, name="No platform", release_date=within_window) | {"platforms": []},
            ],
        ]
    )
    monkeypatch.setattr(igdb_api, "_igdb_query", query)

    assert await igdb_api.fetch_games_by_ids(["1", "2"]) == [{"id": 1, "name": "Game"}]
    upcoming = await igdb_api.fetch_top_upcoming_games(limit=5)

    assert [game.source_game_id for game in upcoming] == ["1"]
    assert await igdb_api.fetch_top_upcoming_games(limit=0) == []


@pytest.mark.parametrize(
    ("entries", "threshold", "expected"),
    [
        ([SimpleNamespace(similarity=0.5, all_styles=10, game_name="A")], 0.6, None),
        ([SimpleNamespace(similarity=0.9, all_styles=None, game_name="A")], 0.6, None),
        ([SimpleNamespace(similarity=0.9, all_styles=12, game_name="A")], 0.6, 12.0),
    ],
)
def test_hltb_client_selects_highest_qualifying_match(
    monkeypatch, entries, threshold, expected
):
    fake_package = ModuleType("howlongtobeatpy")
    client = SimpleNamespace(search=Mock(return_value=entries))
    fake_package.HowLongToBeat = Mock(return_value=client)
    monkeypatch.setitem(sys.modules, "howlongtobeatpy", fake_package)

    result = hltb_client.search_best("Game!", min_similarity=threshold)

    if expected is None:
        assert result is None
    else:
        assert result.hltb_hours == expected
        assert result.matched_name == "A"
    assert len(client.search.call_args_list) == 2
