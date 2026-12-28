from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from config import settings
from tests.conftest import invoke


@pytest.mark.parametrize(
    ("module_name", "registered_names"),
    [
        ("admin", {"отбой", "старт"}),
        ("build", {"билд"}),
        ("games", {"игры"}),
        ("gpt", {"gpt"}),
        ("help", {"команды"}),
        ("hltb", {"hltb"}),
        ("holiday", {"праздник"}),
        ("info", {"инфо"}),
        ("movies", {"фильм"}),
        ("r", {"r"}),
        ("recommendations", {"рек"}),
        ("streams", {"стримы"}),
        ("time_runtime", {"время"}),
        ("timer", {"таймер"}),
    ],
)
def test_setup_registers_commands_with_descriptions(
    command_harness, module_name, registered_names
):
    module, commands = command_harness(module_name)

    assert registered_names <= commands.keys()
    assert all(commands[name].callback for name in registered_names)
    assert module.register_command.call_count >= len(registered_names)
    assert all(call.args[1].strip() for call in module.register_command.call_args_list)


@pytest.mark.asyncio
async def test_build_replies_with_current_build_link(command_harness, make_ctx):
    module, commands = command_harness("build")
    ctx = make_ctx(reply=AsyncMock())

    assert commands["билд"].aliases == ["build"]
    assert module.register_command.call_args.kwargs["aliases"] == ["build"]

    await invoke(commands, "билд", ctx)

    ctx.reply.assert_awaited_once_with(
        "Текущий билд "
        "https://maxroll.gg/poe2/build-guides/eviscerate-master-at-arms-build-guide"
    )
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_timer_status_is_available_without_access(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("timer")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "build_status_message", Mock(return_value="timer status"))

    ctx = make_ctx()
    await invoke(commands, "таймер", ctx)

    ctx.send.assert_awaited_once_with("timer status")


@pytest.mark.asyncio
async def test_timer_denies_non_editor(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("timer")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=SimpleNamespace(role=module.Role.USER)))
    ctx = make_ctx()

    await invoke(commands, "таймер", ctx, args="стоп")

    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_timer_rejects_unparseable_time(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("timer")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "has_access", AsyncMock(return_value=True))
    ctx = make_ctx()

    await invoke(commands, "таймер", ctx, args="nonsense")

    assert "Не понял время" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_timer_starts_with_remaining_text(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("timer")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "has_access", AsyncMock(return_value=True))
    start = AsyncMock()
    monkeypatch.setattr(module, "start_timer", start)
    ctx = make_ctx()

    await invoke(commands, "таймер", ctx, args="10м проверить звук")

    start.assert_awaited_once_with(ctx, 600, "проверить звук")


@pytest.mark.asyncio
async def test_games_without_query_shows_help(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("games")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "custom_delay", AsyncMock())
    monkeypatch.setattr(module, "build_games_help_message", Mock(return_value="games help"))
    ctx = make_ctx()

    await invoke(commands, "игры", ctx)

    ctx.send.assert_awaited_once_with("games help")


@pytest.mark.asyncio
async def test_games_cleans_query_before_lookup(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("games")
    monkeypatch.setattr(module, "check_user_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    response = AsyncMock(return_value="game result")
    monkeypatch.setattr(module, "build_game_response", response)
    ctx = make_ctx()

    await invoke(commands, "игры", ctx, game="  Portal\n ")

    response.assert_awaited_once_with("Portal")
    ctx.send.assert_awaited_once_with("game result")


@pytest.mark.asyncio
async def test_games_skips_when_cooldown_fails(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("games")
    monkeypatch.setattr(module, "check_user_cooldown", Mock(return_value=False))
    response = AsyncMock()
    monkeypatch.setattr(module, "build_game_response", response)
    ctx = make_ctx()

    await invoke(commands, "игры", ctx, game="Portal")

    response.assert_not_awaited()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_streams_without_date_shows_help(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("streams")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "build_streams_help_message", Mock(return_value="streams help"))
    ctx = make_ctx()

    await invoke(commands, "стримы", ctx)

    ctx.send.assert_awaited_once_with("streams help")


@pytest.mark.asyncio
async def test_streams_cleans_date_before_lookup(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("streams")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    response = AsyncMock(return_value="stream details")
    monkeypatch.setattr(module, "build_stream_response", response)
    ctx = make_ctx()

    await invoke(commands, "стримы", ctx, date_query=" 01.02.26 ")

    response.assert_awaited_once_with("01.02.26")
    ctx.send.assert_awaited_once_with("stream details")


@pytest.mark.asyncio
async def test_hltb_deduplicates_by_normalized_query(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("hltb")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    result = AsyncMock(return_value="HLTB result")
    monkeypatch.setattr(module, "get_hltb_info", result)

    async def run_once(key, callback, **kwargs):
        return await callback()

    run_once = AsyncMock(side_effect=run_once)
    monkeypatch.setattr(module, "run_once", run_once)
    ctx = make_ctx()

    await invoke(commands, "hltb", ctx, game="  Portal   2 ")

    assert run_once.await_args.args[0] == "portal 2"
    result.assert_awaited_once_with("  Portal   2 ")
    ctx.send.assert_awaited_once_with("HLTB result")


@pytest.mark.asyncio
async def test_recommendations_without_query_shows_help(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "build_recommendations_help_message", Mock(return_value="recommend help"))
    ctx = make_ctx()

    await invoke(commands, "рек", ctx)

    ctx.send.assert_awaited_once_with("recommend help")


@pytest.mark.asyncio
async def test_recommendations_delete_own_last(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    delete = AsyncMock(return_value=SimpleNamespace(outcome="not_found", message="none"))
    monkeypatch.setattr(module, "delete_own_last_recommendation", delete)
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="-")

    delete.assert_awaited_once_with(user_login="tester")
    ctx.send.assert_awaited_once_with("none")


@pytest.mark.asyncio
async def test_recommendations_streamer_add_requires_permission(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "can_recommend_as_streamer", AsyncMock(return_value=False))
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="+ Portal")

    ctx.send.assert_awaited_once_with("Команда доступна только администраторам.")


@pytest.mark.asyncio
async def test_recommendations_admin_delete_splits_arguments(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    delete = AsyncMock(return_value=SimpleNamespace(outcome="not_found", message="none"))
    monkeypatch.setattr(module, "admin_delete_recommendations", delete)
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="-- user Portal 2")

    delete.assert_awaited_once_with(target_user="user", query="Portal 2", actor_login="tester")


@pytest.mark.asyncio
async def test_holiday_no_arguments_sends_random_holiday(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=[]))
    monkeypatch.setattr(module, "get_random_today", AsyncMock(return_value={"name": "Day", "desc": "Description"}))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("Сегодня: Day | Description")


@pytest.mark.asyncio
async def test_holiday_all_joins_names(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["все"]))
    monkeypatch.setattr(module, "get_all_today_names", AsyncMock(return_value=["One", "Two"]))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("Сегодня: One | Two")


@pytest.mark.asyncio
async def test_holiday_search_formats_matches(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["test"]))
    monkeypatch.setattr(module, "search_holiday", AsyncMock(return_value=[{"date": "01-02", "name": "Test day"}]))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("Найдено: 01-02 Test day")


@pytest.mark.asyncio
async def test_help_finds_command_by_alias(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("help")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    row = SimpleNamespace(id=1, name="games", bot_name="self", description="Game stats", is_visible=True)
    monkeypatch.setattr(module, "_load_active_commands", AsyncMock(return_value=([row], {1: ["игра"]})))
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["!игра"]))
    ctx = make_ctx()

    await invoke(commands, "команды", ctx)

    ctx.send.assert_awaited_once_with("Команда: Game stats")


@pytest.mark.asyncio
async def test_info_reports_unknown_topic(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("info")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "resolve_query", Mock(return_value=None))
    ctx = make_ctx()

    await invoke(commands, "инфо", ctx, "unknown")

    ctx.send.assert_awaited_once_with("MrDestructoid Нет такой информации")


@pytest.mark.asyncio
async def test_reply_layout_requires_reply(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("r")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "extract_reply_message_data", Mock(return_value=(None, None, None)))
    ctx = make_ctx()

    await invoke(commands, "r", ctx)

    assert "ответом на сообщение" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_reply_layout_suppresses_duplicate_translation(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("r")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "extract_reply_message_data", Mock(return_value=("reply-1", "author", "text")))
    monkeypatch.setattr(module, "claim_reply_translation", AsyncMock(return_value=False))
    ctx = make_ctx()

    await invoke(commands, "r", ctx)

    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_movie_current_state_is_sent(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("movies")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "format_movie_for_chat", Mock(return_value="Current movie"))
    ctx = make_ctx()

    await invoke(commands, "фильм", ctx)

    ctx.send.assert_awaited_once_with("Current movie")


@pytest.mark.asyncio
async def test_movie_admin_operation_is_denied(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("movies")
    monkeypatch.setattr(module, "_is_admin", AsyncMock(return_value=False))
    set_movie = Mock()
    monkeypatch.setattr(module, "set_movie", set_movie)
    ctx = make_ctx()

    await invoke(commands, "фильм", ctx, "+", "Title")

    set_movie.assert_not_called()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_movie_invalid_time_shows_format_hint(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("movies")
    monkeypatch.setattr(module, "_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(module, "set_movie_started_time", Mock(return_value=None))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    ctx = make_ctx()

    await invoke(commands, "фильм", ctx, "time", "invalid")

    assert "Формат времени" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("args", "service_name", "service_result", "expected_message"),
    [
        (("+", "Interstellar"), "set_movie", "21:00", "Фильм Interstellar | Начали в 21:00"),
        (("-",), "clear_movie", None, "Фильм сброшен"),
        (("-", "time"), "clear_movie_time", None, "Время начала просмотра сброшено"),
        (("time",), "set_movie_started_time", "21:00", "Время начала просмотра: 21:00"),
        (("time", "21:00"), "set_movie_started_time", "21:00", "Время начала просмотра: 21:00"),
    ],
)
async def test_movie_admin_actions(
    command_harness,
    make_ctx,
    monkeypatch,
    args,
    service_name,
    service_result,
    expected_message,
):
    module, commands = command_harness("movies")
    monkeypatch.setattr(module, "_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    service = Mock(return_value=service_result)
    monkeypatch.setattr(module, service_name, service)
    ctx = make_ctx()

    await invoke(commands, "фильм", ctx, *args)

    if service_name == "set_movie":
        service.assert_called_once_with("Interstellar")
    elif service_name == "set_movie_started_time":
        service.assert_called_once_with(args[1] if len(args) > 1 else None)
    else:
        service.assert_called_once_with()
    ctx.send.assert_awaited_once_with(expected_message)


@pytest.mark.asyncio
async def test_time_command_reports_no_active_stream(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("time_runtime")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "_load_active_session", AsyncMock(return_value=None))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    ctx = make_ctx()

    await invoke(commands, "время", ctx)

    ctx.send.assert_awaited_once_with("Сейчас стрим не идет")


@pytest.mark.asyncio
async def test_admin_command_does_not_change_runtime_when_denied(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("admin")
    monkeypatch.setattr(module, "has_access", AsyncMock(return_value=False))
    was_enabled = module.runtime.BOT_ENABLED
    ctx = make_ctx()

    await invoke(commands, "отбой", ctx)

    assert module.runtime.BOT_ENABLED is was_enabled
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_gpt_rejects_non_admin_without_calling_provider(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("gpt")
    actor = SimpleNamespace(can_command=Mock(return_value=False))
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=actor))
    ask = AsyncMock()
    monkeypatch.setattr(module, "ask_gpt", ask)
    ctx = make_ctx()

    await invoke(commands, "gpt", ctx, question="question")

    ask.assert_not_awaited()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (None, "!gpt"),
        ("   ", "!gpt"),
        ("HTTPS://example.test", "Ссылки запрещены"),
        ("x" * 201, "слишком длинный"),
        ("https://example.test", "Ссылки запрещены"),
    ],
)
async def test_gpt_rejects_invalid_input_before_provider(
    command_harness, make_ctx, monkeypatch, question, expected
):
    module, commands = command_harness("gpt")
    actor = SimpleNamespace(can_command=Mock(return_value=True))
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=actor))
    ask = AsyncMock()
    monkeypatch.setattr(module, "ask_gpt", ask)
    ctx = make_ctx()

    await invoke(commands, "gpt", ctx, question=question)

    assert expected in ctx.send.await_args.args[0]
    ask.assert_not_awaited()


def test_registered_command_names_are_documented(command_harness):
    documentation = Path("docs/CHAT_COMMANDS.md").read_text(encoding="utf-8")
    modules = (
        "admin",
        "build",
        "games",
        "gpt",
        "help",
        "hltb",
        "holiday",
        "info",
        "movies",
        "r",
        "recommendations",
        "streams",
        "time_runtime",
        "timer",
    )

    for module_name in modules:
        module, _commands = command_harness(module_name)
        for call in module.register_command.call_args_list:
            assert f"!{call.args[0]}" in documentation
            assert call.args[1].strip()


@pytest.mark.parametrize(
    "module_name,command,args,operation",
    [
        ("recommendations", "рек", {"game_query": "Celeste"}, "recommend_game"),
        ("recommendations", "рек", {"game_query": "-"}, "delete_own_last_recommendation"),
        ("recommendations", "рек", {"game_query": "- Celeste"}, "delete_own_recommendation_by_title"),
        ("recommendations", "рек", {"game_query": "-- viewer Celeste"}, "admin_delete_recommendations"),
        ("recommendations", "рек", {"game_query": "+ Celeste"}, "can_recommend_as_streamer"),
        ("timer", "таймер", {"args": "стоп"}, "stop_timer"),
        ("movies", "фильм", ["+"], "resolve_actor"),
        ("admin", "отбой", {}, "resolve_actor"),
        ("lotto", "лото", {}, "AsyncSessionLocal"),
    ],
)
async def test_project_write_policy_ignores_chat_changes(
    command_harness, make_ctx, monkeypatch, module_name, command, args, operation,
):
    module, commands = command_harness(module_name)
    monkeypatch.setattr(settings, "PROJECT_READ_ONLY_TWITCH_IDS", frozenset({"123"}))
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "test-channel")
    if hasattr(module, "human_delay"):
        monkeypatch.setattr(module, "human_delay", AsyncMock())
    if hasattr(module, "check_cooldown"):
        monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    attempted = Mock()
    monkeypatch.setattr(module, operation, attempted)
    ctx = make_ctx(channel=SimpleNamespace(name=settings.TWITCH_PRIMARY_CHANNEL))
    ctx.author.moderator = True
    if isinstance(args, dict):
        await invoke(commands, command, ctx, **args)
    else:
        await invoke(commands, command, ctx, *args)
    attempted.assert_not_called()
    ctx.send.assert_not_awaited()


async def test_lotto_ignores_chat_without_a_primary_channel(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("lotto")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", None)
    session_factory = Mock()
    monkeypatch.setattr(module, "AsyncSessionLocal", session_factory)
    ctx = make_ctx()

    await invoke(commands, "лото", ctx)

    session_factory.assert_not_called()
    ctx.send.assert_not_awaited()


async def test_project_write_policy_keeps_recommendation_help(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(settings, "PROJECT_READ_ONLY_TWITCH_IDS", frozenset({"123"}))
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "build_recommendations_help_message", Mock(return_value="Справка"))
    ctx = make_ctx()
    await invoke(commands, "рек", ctx)
    ctx.send.assert_awaited_once_with("Справка")


@pytest.mark.asyncio
async def test_timer_access_accepts_moderator_without_database_lookup(
    command_harness, make_ctx, monkeypatch
):
    module, _commands = command_harness("timer")
    resolve = AsyncMock()
    monkeypatch.setattr(module, "resolve_actor", resolve)
    ctx = make_ctx(author=SimpleNamespace(name="mod", moderator=True))

    assert await module.has_access(ctx) is True
    resolve.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("editor", True),
        ("admin", True),
        ("user", False),
    ],
)
async def test_timer_access_uses_staff_role(
    command_harness, make_ctx, monkeypatch, role, expected
):
    module, _commands = command_harness("timer")
    actor = SimpleNamespace(role=module.Role(role))
    resolve = AsyncMock(return_value=actor)
    monkeypatch.setattr(module, "resolve_actor", resolve)

    assert await module.has_access(make_ctx()) is expected
    resolve.assert_awaited_once_with(twitch_user_id="123", login="tester")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("args", "service_name"),
    [
        ("стоп", "stop_timer"),
        ("возврат", "start_return_timer"),
        ("возврат стоп", "stop_return_timer"),
    ],
)
async def test_timer_dispatches_stop_and_return_actions(
    command_harness, make_ctx, monkeypatch, args, service_name
):
    module, commands = command_harness("timer")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "has_access", AsyncMock(return_value=True))
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    service = AsyncMock()
    monkeypatch.setattr(module, service_name, service)
    ctx = make_ctx()

    await invoke(commands, "таймер", ctx, args=args)

    service.assert_awaited_once_with(ctx)


@pytest.mark.asyncio
async def test_games_non_alphanumeric_query_falls_back_to_help(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("games")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "custom_delay", AsyncMock())
    monkeypatch.setattr(module, "build_games_help_message", Mock(return_value="help"))
    ctx = make_ctx()

    await invoke(commands, "игры", ctx, game="!!!")

    ctx.send.assert_awaited_once_with("help")


@pytest.mark.asyncio
async def test_hltb_command_reports_service_exception(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("hltb")
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "get_hltb_info", AsyncMock(side_effect=RuntimeError("offline")))
    monkeypatch.setattr(module.logger, "exception", Mock())

    async def run_once(_key, callback, **_kwargs):
        return await callback()

    monkeypatch.setattr(module, "run_once", AsyncMock(side_effect=run_once))
    ctx = make_ctx()

    await invoke(commands, "hltb", ctx, game="Hades")

    module.logger.exception.assert_called_once()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_recommendations_adds_regular_game_and_queues_chat_message(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    result = SimpleNamespace(accepted=True, message="Accepted")
    recommend = AsyncMock(return_value=result)
    monkeypatch.setattr(module, "recommend_game", recommend)
    schedule = AsyncMock()
    ctx = make_ctx()
    ctx.bot.recommendation_sheets_sync_scheduler = SimpleNamespace(schedule_sync=schedule)
    ensure_batch = Mock()
    queue_message = AsyncMock()
    monkeypatch.setattr(module, "ensure_recommendation_batch", ensure_batch)
    monkeypatch.setattr(module, "queue_recommendation_chat_message", queue_message)

    await invoke(commands, "рек", ctx, game_query="  Hades  ")

    recommend.assert_awaited_once_with(
        query="Hades", user_login="tester", user_display_name="Tester"
    )
    schedule.assert_awaited_once_with(reason="recommendation_added")
    ensure_batch.assert_called_once_with("test-channel", ctx.send)
    queue_message.assert_awaited_once_with(
        channel_key="test-channel",
        user_display_name="Tester",
        message="Accepted",
        accepted=True,
    )
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_recommendations_deletes_own_title(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    delete = AsyncMock(return_value=SimpleNamespace(outcome="deleted", message="Deleted"))
    monkeypatch.setattr(module, "delete_own_recommendation_by_title", delete)
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="- Hades")

    delete.assert_awaited_once_with(query="Hades", user_login="tester")
    ctx.send.assert_awaited_once_with("Deleted")


@pytest.mark.asyncio
async def test_recommendations_adds_streamer_game_only_after_permission(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "can_recommend_as_streamer", AsyncMock(return_value=True))
    monkeypatch.setattr(
        module,
        "recommend_game",
        AsyncMock(return_value=SimpleNamespace(accepted=False, message="Rejected")),
    )
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="+  Portal  ")

    module.recommend_game.assert_awaited_once_with(
        query="Portal",
        user_login=module.RECOMMENDATIONS_STREAMER_LOGIN,
        user_display_name=module.RECOMMENDATIONS_STREAMER_DISPLAY_NAME,
    )
    ctx.send.assert_awaited_once_with("Rejected")


@pytest.mark.asyncio
async def test_recommendations_cooldown_short_circuits(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("recommendations")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=False))
    recommend = AsyncMock()
    monkeypatch.setattr(module, "recommend_game", recommend)
    ctx = make_ctx()

    await invoke(commands, "рек", ctx, game_query="Hades")

    recommend.assert_not_awaited()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_help_lists_only_visible_commands(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("help")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    rows = [
        SimpleNamespace(id=1, name="timer", bot_name="self", description="timer", is_visible=True),
        SimpleNamespace(id=2, name="hidden", bot_name="self", description="hidden", is_visible=False),
        SimpleNamespace(id=3, name="external", bot_name="Other", description="external", is_visible=True),
    ]
    monkeypatch.setattr(module, "_load_active_commands", AsyncMock(return_value=(rows, {})))
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=[]))
    ctx = make_ctx()

    await invoke(commands, "команды", ctx)

    response = ctx.send.await_args.args[0]
    assert "Команды чата: !timer" in response
    assert "Other: !external" in response
    assert "!hidden" not in response


@pytest.mark.asyncio
async def test_help_reports_empty_command_list(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("help")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "_load_active_commands", AsyncMock(return_value=([], {})))
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=[]))
    ctx = make_ctx()

    await invoke(commands, "команды", ctx)

    ctx.send.assert_awaited_once_with("Команд не найдено")


@pytest.mark.asyncio
async def test_help_describes_command_without_description(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("help")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    row = SimpleNamespace(id=12, name="unknown", bot_name="OtherBot", description=" ")
    monkeypatch.setattr(module, "_load_active_commands", AsyncMock(return_value=([row], {})))
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["unknown"]))
    ctx = make_ctx()

    await invoke(commands, "команды", ctx)

    ctx.send.assert_awaited_once_with("Команда !unknown (команда OtherBot) — описание не задано")


@pytest.mark.asyncio
async def test_holiday_formats_date_results_and_index(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["08.03"]))
    holidays = [{"name": "Holiday A"}, {"name": "Holiday B"}]
    monkeypatch.setattr(module, "get_holidays_by_date", AsyncMock(return_value=holidays))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("08-03: Holiday A | Holiday B")


@pytest.mark.asyncio
async def test_holiday_date_with_index_fetches_selected_item(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["08/03", "2"]))
    monkeypatch.setattr(module, "get_holidays_by_date", AsyncMock(return_value=[{}, {}]))
    get_by_index = AsyncMock(return_value={"name": "Holiday B", "desc": "Details"})
    monkeypatch.setattr(module, "get_by_index", get_by_index)
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    get_by_index.assert_awaited_once_with("08-03", 1)
    ctx.send.assert_awaited_once_with("08-03: Holiday B | Details")


@pytest.mark.asyncio
async def test_holiday_date_without_results_reports_not_found(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["31-12"]))
    monkeypatch.setattr(module, "get_holidays_by_date", AsyncMock(return_value=[]))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("Не найдено праздников на эту дату")


@pytest.mark.asyncio
async def test_holiday_returns_requested_number_for_today(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["2"]))
    monkeypatch.setattr(module, "get_today_key", Mock(return_value="12-02"))
    get_by_index = AsyncMock(return_value={"name": "Second", "desc": "Details"})
    monkeypatch.setattr(module, "get_by_index", get_by_index)
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    get_by_index.assert_awaited_once_with("12-02", 1)
    ctx.send.assert_awaited_once_with("Сегодня: Second | Details")


@pytest.mark.asyncio
async def test_holiday_empty_search_reports_no_matches(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("holiday")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "split_command_args", Mock(return_value=["unknown"]))
    monkeypatch.setattr(module, "search_holiday", AsyncMock(return_value=[]))
    ctx = make_ctx()

    await invoke(commands, "праздник", ctx)

    ctx.send.assert_awaited_once_with("Ничего не найдено damn")


@pytest.mark.asyncio
async def test_info_formats_known_topic(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("info")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "resolve_query", Mock(return_value=("streamer", "Mishgan")))
    monkeypatch.setattr(module, "format_for_chat", Mock(return_value="Streamer info"))
    ctx = make_ctx()

    await invoke(commands, "инфо", ctx)

    module.resolve_query.assert_called_once_with("стример")
    ctx.send.assert_awaited_once_with("Streamer info")


@pytest.mark.asyncio
async def test_reply_layout_sends_translated_reply(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("r")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "extract_reply_message_data", Mock(return_value=("id", "Author", "ghbdtn")))
    monkeypatch.setattr(module, "claim_reply_translation", AsyncMock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "build_reply_translation_response", Mock(return_value="Привет"))
    ctx = make_ctx()

    await invoke(commands, "r", ctx)

    ctx.send.assert_awaited_once_with("Привет")


@pytest.mark.asyncio
async def test_admin_authorized_stop_and_start_are_idempotent(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("admin")
    monkeypatch.setattr(module, "has_access", AsyncMock(return_value=True))
    monkeypatch.setattr(module.runtime, "BOT_ENABLED", True)
    ctx = make_ctx()

    await invoke(commands, "отбой", ctx)
    assert module.runtime.BOT_ENABLED is False
    await invoke(commands, "отбой", ctx)
    assert "уже выключен" in ctx.send.await_args.args[0]

    await invoke(commands, "старт", ctx)
    assert module.runtime.BOT_ENABLED is True
    await invoke(commands, "старт", ctx)
    assert "уже работает" in ctx.send.await_args.args[0]
    assert ctx.send.await_count == 4


@pytest.mark.asyncio
async def test_gpt_authorized_question_sends_trimmed_response(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("gpt")
    actor = SimpleNamespace(can_command=Mock(return_value=True))
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=actor))
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "ask_gpt", AsyncMock(return_value="  short\nanswer  "))
    ctx = make_ctx()

    await invoke(commands, "gpt", ctx, question="question")

    ctx.send.assert_awaited_once_with("MrDestructoid short answer")


@pytest.mark.asyncio
async def test_gpt_truncates_long_provider_response(command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("gpt")
    actor = SimpleNamespace(can_command=Mock(return_value=True))
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=actor))
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    monkeypatch.setattr(module, "ask_gpt", AsyncMock(return_value="a" * 160))
    ctx = make_ctx()

    await invoke(commands, "gpt", ctx, question="question")

    response = ctx.send.await_args.args[0]
    assert len(response.removeprefix("MrDestructoid ")) == 150
    assert response.endswith("...")


@pytest.mark.asyncio
async def test_gpt_reports_empty_answer_and_provider_failure(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("gpt")
    actor = SimpleNamespace(can_command=Mock(return_value=True))
    monkeypatch.setattr(module, "resolve_actor", AsyncMock(return_value=actor))
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    ask = AsyncMock(return_value=None)
    monkeypatch.setattr(module, "ask_gpt", ask)
    ctx = make_ctx()

    await invoke(commands, "gpt", ctx, question="question")
    assert "не знаю ответа" in ctx.send.await_args.args[0]

    ask.side_effect = RuntimeError("offline")
    await invoke(commands, "gpt", ctx, question="question")
    assert "временно недоступен" in ctx.send.await_args.args[0]


def test_time_message_handles_missing_and_invalid_start(command_harness):
    module, _commands = command_harness("time_runtime")

    assert module._build_time_message({"started_at": None}) is None
    assert module._build_time_message({"started_at": "not a date"}) is None


def test_time_message_uses_category_when_no_segments(command_harness):
    module, _commands = command_harness("time_runtime")
    started_at = datetime.now(timezone.utc).isoformat()

    message = module._build_time_message(
        {"started_at": started_at, "category_name": "Just Chatting", "game_segments": []}
    )

    assert "Стрим идет" in message
    assert "Just Chatting" in message


def test_time_message_skips_invalid_segments_and_collapses_adjacent_categories(
    command_harness,
):
    module, _commands = command_harness("time_runtime")
    message = module._build_time_message(
        {
            "started_at": "2026-01-01T10:00:00+00:00",
            "game_segments": [
                {"category_name": "Invalid", "started_at": "bad"},
                {"category_name": "Hades", "started_at": "2026-01-01T10:00:00+00:00", "ended_at": "2026-01-01T10:10:00+00:00"},
                {"category_name": "Hades", "started_at": "2026-01-01T10:10:00+00:00", "ended_at": "2026-01-01T10:20:00+00:00"},
            ],
        }
    )

    assert message.count("[Hades]") == 1


def test_time_message_limits_segment_history_to_six_categories(command_harness):
    module, _commands = command_harness("time_runtime")
    segments = [
        {
            "category_name": f"Game {index}",
            "started_at": f"2026-01-01T10:{index:02}:00+00:00",
            "ended_at": f"2026-01-01T10:{index + 1:02}:00+00:00",
        }
        for index in range(8)
    ]

    message = module._build_time_message(
        {"started_at": "2026-01-01T10:00:00+00:00", "game_segments": segments}
    )

    assert "..." in message
    assert "[Game 7]" in message
    assert "[Game 0]" not in message


@pytest.mark.asyncio
async def test_time_command_sends_active_session_summary(
    command_harness, make_ctx, monkeypatch
):
    module, commands = command_harness("time_runtime")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "_load_active_session", AsyncMock(return_value={"status": "active"}))
    monkeypatch.setattr(module, "_build_time_message", Mock(return_value="Stream time"))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    ctx = make_ctx()

    await invoke(commands, "время", ctx)

    ctx.send.assert_awaited_once_with("Stream time")
