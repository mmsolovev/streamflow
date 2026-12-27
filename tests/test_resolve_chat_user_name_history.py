from datetime import datetime

from pipeline.orchestrator.resolve_chat_user_name_history import (
    HistoryEntry,
    LegacyIdentity,
    ResolveStats,
    dates_overlap,
    fetch_name_history,
    load_cursor_state,
    parse_history,
    save_cursor_state,
)


def test_parse_history_returns_only_historical_names():
    entries = parse_history(
        [
            {
                "user_login": "tabula_russia",
                "first_timestamp": "2020-01-01T00:00:00Z",
                "last_timestamp": "2024-01-01T00:00:00Z",
            },
            {
                "user_login": "tabula",
                "first_timestamp": "2024-01-01T00:00:00Z",
                "last_timestamp": "2026-01-01T00:00:00Z",
            },
        ],
        current_login="tabula",
    )
    assert [entry.login for entry in entries] == ["tabula_russia"]


def test_dates_overlap_prevents_recycled_name_match():
    legacy = LegacyIdentity(
        10,
        "tabula_russia",
        datetime(2025, 1, 1),
        datetime(2025, 2, 1),
    )
    old_period = HistoryEntry(
        "tabula_russia",
        datetime(2020, 1, 1),
        datetime(2024, 1, 1),
    )
    assert not dates_overlap(legacy, old_period)


def test_cursor_state_is_written_atomically_and_read_back():
    from pathlib import Path

    path = Path("storage/cache/.test_name_history_state.json")
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        save_cursor_state(path, next_after_user_id=107, completed=False)

        state = load_cursor_state(path)
        assert state["version"] == 1
        assert state["next_after_user_id"] == 107
        assert state["completed"] is False
        assert not temporary.exists()
    finally:
        path.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)


def test_http_400_is_cached_as_empty_history():
    import asyncio
    from pathlib import Path

    class Response:
        status = 400

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    class Http:
        def __init__(self):
            self.calls = 0

        def get(self, *_args, **_kwargs):
            self.calls += 1
            return Response()

    path = Path("storage/cache/.test_name_history_400.json")
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        cache = {}
        stats = ResolveStats()
        http = Http()
        payload, no_history = asyncio.run(
            fetch_name_history(
                http,
                "ネバダ",
                cache=cache,
                cache_path=path,
                cache_ttl_days=30,
                delay_seconds=0,
                retries=1,
                stats=stats,
            )
        )

        assert payload == []
        assert no_history is False
        assert stats.ttv_bad_requests == 1
        assert stats.ttv_failures == 0

        cached_payload, _ = asyncio.run(
            fetch_name_history(
                http,
                "ネバダ",
                cache=cache,
                cache_path=path,
                cache_ttl_days=30,
                delay_seconds=0,
                retries=1,
                stats=stats,
            )
        )
        assert cached_payload == []
        assert http.calls == 1
    finally:
        path.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)


def test_cache_save_survives_windows_destination_lock(monkeypatch):
    import pipeline.orchestrator.resolve_chat_user_name_history as resolver
    from pathlib import Path

    path = Path("storage/cache/.test_name_history_locked.json")

    def locked_replace(*_args):
        raise PermissionError(5, "locked")

    monkeypatch.setattr(resolver.os, "replace", locked_replace)
    monkeypatch.setattr(resolver.time, "sleep", lambda _seconds: None)

    try:
        resolver.save_cache(path, {"example": {"status": "ok"}})
        assert not list(path.parent.glob(f".{path.name}.*.tmp"))
    finally:
        path.unlink(missing_ok=True)
