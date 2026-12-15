from datetime import datetime

from pipeline.orchestrator.resolve_chat_user_name_history import (
    HistoryEntry,
    LegacyIdentity,
    dates_overlap,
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
