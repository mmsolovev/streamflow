from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from utils.time_utils import utc_now_naive
from pipeline.ingest.twitchtracker_parser import (
    StreamGameEntry,
    StreamPageData,
    TitleChange,
    TwitchTrackerGameRow,
)
from pipeline.load.load_game_stats import _divergence
from pipeline.load.load_participants import (
    extract_participants_from_title,
    extract_participants_from_titles,
)
from pipeline.load.load_stream_games import unique_in_order
from pipeline.load.load_stream_page import _parse_title_time
from pipeline.transform import (
    games_transform,
    igdb_transform,
    recommendations_transform,
    streams_transform,
    stream_page_transform,
    twitchtracker_transform,
    utils_transform,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  HADES \t II ", "hades ii"),
        ("Straße", "strasse"),
        ("", ""),
    ],
)
def test_normalize_key_collapses_whitespace_and_case(raw, expected):
    assert utils_transform.normalize_key(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, []),
        ("", []),
        (" PC, , Action ,RPG ", ["PC", "Action", "RPG"]),
    ],
)
def test_parse_csv_discards_empty_tokens(raw, expected):
    assert utils_transform.parse_csv(raw) == expected


def test_dedup_keep_order_uses_normalized_keys_but_preserves_original_values():
    assert utils_transform.dedup_keep_order(
        [" Action ", "action", "RPG", "", "  ", "RPG"]
    ) == [" Action ", "RPG"]
    assert utils_transform.normalize_genres_text("Action, action, RPG, , RPG") == "Action, RPG"
    assert utils_transform.normalize_genres_text(" , ") is None


def test_is_blank_only_treats_none_and_empty_strings_as_blank():
    assert utils_transform.is_blank(None)
    assert utils_transform.is_blank("  ")
    assert not utils_transform.is_blank(0)
    assert not utils_transform.is_blank(False)


@pytest.mark.parametrize(
    ("title", "participants", "games", "genre_texts", "expected"),
    [
        ("IRL кукинг", False, ["Just Chatting"], ["Talk"], "IRL, Talk"),
        ("Игрокон с @EviKey", True, ["Game"], ["RPG, Action", "action"], "Action, RPG, Кооп"),
        ("Ordinary stream", False, ["Game"], [None], None),
        ("киРЛ", False, [], [], None),
    ],
)
def test_compute_stream_genres_applies_rules_and_stable_order(
    title, participants, games, genre_texts, expected
):
    assert streams_transform.compute_stream_genres(
        title=title,
        has_participants=participants,
        game_names=games,
        game_genres_texts=genre_texts,
    ) == expected


def test_vod_index_extracts_date_and_candidates_prefers_exact_day():
    vods = [
        {"created_at": "2026-03-01T22:00:00Z", "stream_id": "1"},
        {"created_at": "2026-03-02T03:00:00Z", "stream_id": "2"},
    ]
    index = streams_transform.build_vods_index(vods)

    assert list(index) == [date(2026, 3, 1), date(2026, 3, 2)]
    assert streams_transform.pick_vod_candidates(
        vods_by_date=index, stream_date=date(2026, 3, 2)
    ) == [vods[1]]
    assert streams_transform.pick_vod_candidates(
        vods_by_date=index, stream_date=date(2026, 3, 3)
    ) == [vods[1]]
    assert streams_transform.extract_stream_id_from_vod({"stream_id": " 99 "}) == "99"
    assert streams_transform.extract_stream_id_from_vod({"stream_id": "0"}) is None
    assert streams_transform.extract_stream_id_from_vod({}) is None


@pytest.mark.parametrize(
    ("stream_date", "stream_title", "vod", "expected"),
    [
        (datetime(2026, 1, 1), "different title", {"created_at": "2026-01-01T20:00:00Z"}, True),
        (datetime(2026, 1, 1), "Long Stream Title", {"created_at": "2026-01-02T20:00:00Z", "title": "Long Stream Title VOD"}, True),
        (datetime(2026, 1, 1), "Long Stream Title", {"created_at": "2026-01-03T20:00:00Z", "title": "Long Stream Title"}, False),
        (datetime(2026, 1, 1), "", {"created_at": "2026-01-02T20:00:00Z", "title": "Other"}, False),
    ],
)
def test_is_match_requires_date_or_nearby_title_overlap(
    stream_date, stream_title, vod, expected
):
    stream = streams_transform.StreamForVodMatch(id=1, date=stream_date, title=stream_title)
    assert streams_transform.is_match(stream, vod) is expected


def test_igdb_parse_release_date_handles_unix_timestamp_and_invalid_values():
    parsed, precision = igdb_transform.parse_release_date("0")
    assert parsed == datetime(1970, 1, 1)
    assert precision == "day"
    assert igdb_transform.parse_release_date(None) == (None, "unknown")
    assert igdb_transform.parse_release_date("not a timestamp") == (None, "unknown")


def test_igdb_pick_best_match_prefers_exact_case_insensitive_name():
    first = {"name": "Hades II"}
    exact = {"name": "HADES"}
    assert igdb_transform.pick_best_match([first, exact], "Hades") is exact
    assert igdb_transform.pick_best_match([first], "Hades") is first
    assert igdb_transform.pick_best_match([], "Hades") is None


def test_igdb_rating_text_includes_only_present_rating_components():
    assert igdb_transform.build_rating_text({}) is None
    assert igdb_transform.build_rating_text(
        {
            "total_rating": 91.4,
            "total_rating_count": 123,
            "aggregated_rating": 88.6,
            "aggregated_rating_count": 10,
        }
    ) == "IGDB 91/100 | оценок 123 | critic 89/100 | critic votes 10"


def test_igdb_extracts_steam_sites_and_normalizes_cover_url():
    websites = [
        {"url": "https://example.com"},
        {"url": "https://store.steampowered.com/app/123"},
    ]
    assert igdb_transform.extract_steam_url(websites) == websites[1]["url"]
    assert igdb_transform.extract_steam_url([{"url": "https://example.com"}]) is None
    assert igdb_transform.normalize_cover_url({"url": "//images.test/cover"}) == "https://images.test/cover"
    assert igdb_transform.normalize_cover_url({"url": "/t_cover/cover.jpg"}) == "https://images.igdb.com/t_cover/cover.jpg"
    assert igdb_transform.normalize_cover_url({"url": "https://cdn.test/c.jpg"}) == "https://cdn.test/c.jpg"
    assert igdb_transform.normalize_cover_url(None) is None


def _stream_page(*, day=date(2026, 1, 1), started_at=None, title="Stream"):
    return StreamPageData(
        date=day,
        started_at=started_at or datetime.combine(day, datetime.min.time()),
        ended_at=None,
        duration_minutes=120,
        avg_viewers=10,
        peak_viewers=20,
        followers_gained=3,
        title_changes=[TitleChange("0:00", None, title)],
        games=[],
    )


def test_stream_page_index_normalizes_datetime_dates():
    page_a = _stream_page()
    page_b = _stream_page(day=datetime(2026, 1, 2, 12))

    index = stream_page_transform.build_stream_pages_index([page_a, page_b])

    assert set(index) == {date(2026, 1, 1), date(2026, 1, 2)}


def test_stream_page_resolver_prefers_nearest_vod_with_title_overlap():
    page = _stream_page(
        started_at=datetime(2026, 1, 1, 18),
        title="Hades II challenge",
    )
    vods = [
        {"created_at": "2026-01-01T18:20:00Z", "title": "Other game", "stream_id": "far-title"},
        {"created_at": "2026-01-01T20:00:00Z", "title": "Hades II challenge VOD", "stream_id": "match"},
    ]

    result = stream_page_transform.resolve_external_id(
        page, {date(2026, 1, 1): vods}
    )

    assert result == "match"


def test_stream_page_resolver_handles_invalid_and_legacy_candidates():
    page = _stream_page(day=date(2026, 1, 2), title="Exact title")

    assert stream_page_transform.resolve_external_id(
        page, {date(2026, 1, 2): [{"created_at": "bad", "stream_id": "1"}]}
    ) is None
    assert stream_page_transform.resolve_external_id(
        page,
        {date(2026, 1, 1): [{"created_at": "2026-01-01T10:00:00Z", "title": "Exact title VOD", "stream_id": "legacy"}]},
    ) == "legacy"


def test_recommendation_normalization_and_status_rules():
    assert recommendations_transform.normalize_user_login("  MIXed   Name ") == "mixed name"
    assert recommendations_transform.normalize_recommendation_name("Hades: II!") == "hades ii"

    now = utc_now_naive()
    assert recommendations_transform.determine_recommendation_status(
        release_date=None, source_name="igdb"
    ) == recommendations_transform.STATUS_UPCOMING
    assert recommendations_transform.determine_recommendation_status(
        release_date=now - timedelta(days=5), source_name="igdb"
    ) == recommendations_transform.STATUS_DELETABLE_IGDB
    assert recommendations_transform.determine_recommendation_status(
        release_date=now - timedelta(hours=12), source_name="igdb"
    ) == recommendations_transform.STATUS_RELEASED
    assert recommendations_transform.determine_recommendation_status(
        release_date=now - timedelta(days=5), source_name="tabula"
    ) == recommendations_transform.STATUS_RELEASED
    assert recommendations_transform.determine_recommendation_status(
        release_date=None
    ) == recommendations_transform.STATUS_RELEASED
    assert recommendations_transform.determine_recommendation_status(
        release_date=now, matched_game=object()
    ) == recommendations_transform.STATUS_STREAMED


def test_twitchtracker_transform_merges_duplicates_by_quality_then_sorts():
    rows = [
        TwitchTrackerGameRow("Game", 5, 10, 100, 200, 1.0, datetime(2026, 1, 1)),
        TwitchTrackerGameRow("Game", 2, 9, 90, 180, 0.8, datetime(2026, 1, 2)),
        TwitchTrackerGameRow("Game", 3, 20, 200, 300, 2.0, datetime(2026, 1, 2)),
        TwitchTrackerGameRow("Alpha", 2, 4, 20, 40, 0.2, datetime(2026, 1, 1)),
    ]

    result = twitchtracker_transform.merge_twitchtracker_game_rows(rows)

    assert [(row.name, row.rank) for row in result] == [("Alpha", 2), ("Game", 3)]
    assert result[1].hours_streamed == 20


def test_games_transform_only_fills_blank_fields_and_normalizes_genres():
    row = games_transform.GamesMetaRowView(
        game_id=1,
        game_name="Game",
        hltb_hours=0,
        steam_url="already set",
        platforms_text=None,
        genres_text="",
    )
    igdb = games_transform.IgdbMetaView(
        steam_url="replacement",
        platforms_text="PC",
        genres_text="Action, action, RPG",
    )

    assert games_transform.build_patch(row, hltb_hours=12, igdb=igdb) == {
        "hltb_hours": 12.0,
        "platforms_text": "PC",
        "genres_text": "Action, RPG",
    }


def test_load_layer_pure_mappers_cover_titles_participants_and_divergence():
    assert unique_in_order(["Hades", "Hades", "Portal"]) == ["Hades", "Portal"]
    assert extract_participants_from_title("with @Alice and @ALICE + @Bob") == ["alice", "bob"]
    assert extract_participants_from_titles(["Game", "with @Alice", "later @Bob and @alice"]) == [
        "alice",
        "bob",
    ]
    assert _parse_title_time("12:45", datetime(2026, 1, 1, 0)) == datetime(2026, 1, 1, 9, 45)
    assert _parse_title_time("invalid", datetime(2026, 1, 1, 1)) == datetime(2025, 12, 31, 22, 0)
    assert _divergence(1, "duration", 10, None) is None
    assert _divergence(1, "duration", 10, 10) is None
    assert _divergence(1, "duration", 10, 12) == {
        "game_id": 1,
        "field": "duration",
        "tt_value": "10",
        "computed_value": "12",
    }
