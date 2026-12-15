from datetime import datetime
from zoneinfo import ZoneInfo

from pipeline.orchestrator.import_chat_logs import parse_line, synthetic_message_id


def test_parse_archived_chat_line_converts_local_time_to_utc():
    message = parse_line(
        "[2025-06-14 14:17:26] #tabula_russia deathcom2: привет",
        source="tabula_2025-06-14.txt",
        line_number=1,
        local_timezone=ZoneInfo("Europe/Moscow"),
    )

    assert message is not None
    assert message.channel == "tabula_russia"
    assert message.login == "deathcom2"
    assert message.message == "привет"
    assert message.created_at == datetime(2025, 6, 14, 11, 17, 26)
    assert message.synthetic_id.startswith("archive:")


def test_parser_accepts_colons_inside_message():
    message = parse_line(
        "[2026-01-03 00:00:04] #tabula user: time: 12:30",
        source="sample.txt",
        line_number=7,
        local_timezone=ZoneInfo("UTC"),
    )
    assert message is not None
    assert message.message == "time: 12:30"


def test_malformed_line_is_skipped():
    assert (
        parse_line(
            "not a twitch archive line",
            source="sample.txt",
            line_number=1,
            local_timezone=ZoneInfo("UTC"),
        )
        is None
    )


def test_synthetic_id_is_stable_and_sensitive_to_source_position():
    first = synthetic_message_id("a.txt", 1, "same")
    assert first == synthetic_message_id("a.txt", 1, "same")
    assert first == synthetic_message_id("a.txt", 1, "edited text")
    assert first != synthetic_message_id("a.txt", 2, "same")
