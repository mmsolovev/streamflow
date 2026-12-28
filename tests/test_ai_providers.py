"""Exercise the real provider chain with offline SDK substitutes."""
import asyncio
import importlib.util
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, call

import openai
import pytest
from google import genai

from services import gemini_service as gemini
from services import gpt_service as gpt


SUMMARY = "Explore the underground world."
LONG_TEXT = "Описание " * 20


def completion(content):
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")
    return SimpleNamespace(choices=[choice])


@pytest.fixture
def providers(monkeypatch):
    generate = AsyncMock(return_value=SimpleNamespace(text=None))
    client = MagicMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.models.generate_content = generate
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini")
    monkeypatch.setattr(genai, "Client", Mock(return_value=client))

    router_client = MagicMock()
    router_client.__aenter__.return_value = router_client
    create = AsyncMock(return_value=completion(None))
    router_client.chat.completions.create = create
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-router")
    monkeypatch.setattr(openai, "AsyncOpenAI", Mock(return_value=router_client))
    spec = importlib.util.find_spec("services.openrouter_service")
    router = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, router)
    spec.loader.exec_module(router)
    monkeypatch.setattr(router, "MODELS", ["first", "second"])
    delay = AsyncMock()
    monkeypatch.setattr(router, "asyncio", SimpleNamespace(
        get_running_loop=asyncio.get_running_loop, to_thread=asyncio.to_thread,
        timeout=asyncio.timeout, timeout_at=asyncio.timeout_at,
        TimeoutError=asyncio.TimeoutError, sleep=delay,
    ))
    legacy = Mock(return_value=None)
    monkeypatch.setattr(gpt, "_legacy_create", legacy)
    return SimpleNamespace(gemini=generate, router=create, legacy=legacy, delay=delay, api=router)


async def test_primary_chat_trims_prompt_and_stops_after_success(providers):
    providers.gemini.return_value = SimpleNamespace(text=" Ответ \n")
    assert await gpt.ask_gpt(" Вопрос ") == "Ответ"
    request = providers.gemini.await_args.kwargs
    assert request["contents"] == "Вопрос"
    assert request["config"].system_instruction == gemini.CHAT_SYSTEM_PROMPT
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()


@pytest.mark.parametrize("translated", ["Добрый вечер!", None])
async def test_chat_translation_uses_parent_message(providers, command_harness, make_ctx, monkeypatch, translated):
    module, commands = command_harness("t")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    monkeypatch.setattr(module, "human_delay", AsyncMock())
    providers.gemini.return_value = SimpleNamespace(text=translated)
    ctx = make_ctx(message=SimpleNamespace(
        text="!t",
        reply=SimpleNamespace(
            parent_message_id="original",
            parent_user=SimpleNamespace(display_name="Viewer"),
            parent_message_body="  Good evening!  ",
        ),
    ))

    await commands["t"].callback(ctx)

    providers.gemini.assert_awaited_once()
    request = providers.gemini.await_args.kwargs
    assert request["contents"] == "Good evening!"
    assert request["config"].system_instruction == gemini.CHAT_TRANSLATION_SYSTEM_PROMPT
    expected = (
        "Перевод Gemini · Viewer: Добрый вечер!" if translated
        else "MrDestructoid Перевод временно недоступен"
    )
    ctx.send.assert_awaited_once_with(expected)
    providers.router.assert_not_called()


async def test_chat_translation_without_reply_skips_provider(providers, command_harness, make_ctx, monkeypatch):
    module, commands = command_harness("t")
    monkeypatch.setattr(module, "check_cooldown", Mock(return_value=True))
    ctx = make_ctx()

    await commands["t"].callback(ctx)

    providers.gemini.assert_not_awaited()
    ctx.send.assert_awaited_once_with("MrDestructoid Используй !t ответом на сообщение")


async def test_missing_key_switches_models_without_retry(providers, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    providers.router.side_effect = [TimeoutError(), completion(" Ответ ")]
    assert await gpt.ask_gpt("Вопрос") == "Ответ"
    providers.gemini.assert_not_awaited()
    assert [c.kwargs["model"] for c in providers.router.call_args_list] == ["first", "second"]
    assert providers.router.call_args.kwargs["messages"][-1] == {"role": "user", "content": "Вопрос"}
    providers.delay.assert_not_awaited()
    providers.legacy.assert_not_called()


async def test_chat_uses_last_provider_only_after_exhausting_models(providers):
    providers.gemini.side_effect = TimeoutError()
    providers.router.side_effect = ConnectionError()
    providers.legacy.return_value = " Краткий\n ответ "
    assert await gpt.ask_gpt("Вопрос") == "Краткий ответ"
    assert providers.router.call_count == 2
    assert providers.legacy.call_args.kwargs["messages"][-1]["content"] == "Вопрос"


@pytest.mark.parametrize("failure", [None, TimeoutError()])
async def test_chat_reports_total_failure(providers, failure):
    providers.legacy.side_effect = failure
    with pytest.raises(RuntimeError, match="All AI providers failed"):
        await gpt.ask_gpt("Вопрос")
    providers.legacy.assert_called_once()


async def test_cancelling_chat_does_not_start_more_requests(providers):
    providers.gemini.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await gpt.ask_gpt("Вопрос")
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()


async def test_invalid_input_skips_all_sdks(providers):
    with pytest.raises(gemini.GeminiServiceError):
        await gemini.ask_gemini("  ")
    for service in (gpt, gemini, providers.api):
        assert await service.generate_short_description("  short  ") is None
        assert await service.generate_short_description(None) is None
        assert await service.translate_description_to_russian(" x ") is None
    providers.gemini.assert_not_awaited()
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()


async def test_description_at_limit_preserves_game_context(providers):
    providers.gemini.return_value = SimpleNamespace(text="я" * 170)
    assert await gpt.generate_short_description(SUMMARY, " Hades ") == "я" * 170
    request = providers.gemini.await_args.kwargs
    assert request["contents"] == f"Название игры: Hades\nАнглийское описание: {SUMMARY}"
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()


async def test_description_rejects_refusals_english_and_overlong_answers(providers):
    providers.gemini.return_value = SimpleNamespace(text="я" * 171)
    providers.router.side_effect = [
        completion("НЕ МОГУ помочь"), completion("English only"),
        completion("я" * 171), completion(" Подземный\n мир "),
    ]
    assert await gpt.generate_short_description(SUMMARY, " Hades ") == "Подземный мир"
    assert providers.router.call_count == 4
    assert "Название игры: Hades\n" in providers.router.call_args.kwargs["messages"][-1]["content"]
    providers.legacy.assert_not_called()


@pytest.mark.parametrize(("reply", "expected"), [
    (" Мир\n теней ", "Мир теней"), ("не могу помочь", None), (LONG_TEXT, None),
    ("English", None), (None, None), (TimeoutError(), None),
])
async def test_description_validates_last_resort_and_respects_retry_delay(providers, reply, expected):
    providers.gemini.side_effect = TimeoutError()
    providers.router.side_effect = [TimeoutError(), completion(None), ConnectionError(), completion("")]
    providers.legacy.side_effect = [reply]
    assert await gpt.generate_short_description(SUMMARY) == expected
    assert providers.delay.await_args_list[:3] == [
        call(providers.api.RETRY_DELAY), call(providers.api.FREE_MODEL_RATE_LIMIT_DELAY),
        call(providers.api.RETRY_DELAY),
    ]
    assert SUMMARY in providers.legacy.call_args.kwargs["messages"][-1]["content"]


@pytest.mark.parametrize("provider", ["gemini", "router", "legacy"])
async def test_full_translation_is_not_truncated_to_short_description(providers, provider):
    providers.gemini.return_value = SimpleNamespace(text=LONG_TEXT if provider == "gemini" else SUMMARY)
    providers.router.side_effect = [TimeoutError(), completion(LONG_TEXT if provider == "router" else SUMMARY)]
    providers.legacy.return_value = LONG_TEXT
    assert await gpt.translate_description_to_russian(SUMMARY) == LONG_TEXT.strip()
    assert providers.gemini.await_args.kwargs["config"].max_output_tokens == 1200
    assert providers.router.call_count == (0 if provider == "gemini" else 2)
    assert providers.legacy.call_count == int(provider == "legacy")


@pytest.mark.parametrize("reply", ["Still English", TimeoutError()])
async def test_unavailable_translation_returns_none(providers, reply):
    providers.legacy.side_effect = [reply]
    assert await gpt.translate_description_to_russian(SUMMARY) is None
    providers.legacy.assert_called_once()


async def test_optional_router_import_failure_still_allows_legacy_fallback(providers, monkeypatch):
    monkeypatch.setitem(sys.modules, "services.openrouter_service", None)
    providers.legacy.side_effect = ["Кратко", LONG_TEXT]
    assert await gpt.generate_short_description(SUMMARY) == "Кратко"
    assert await gpt.translate_description_to_russian(SUMMARY) == LONG_TEXT.strip()
    providers.router.assert_not_called()


async def test_chat_budget_cancels_slow_primary_and_closes_clients(providers, monkeypatch):
    async def hang(**kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(gpt, "GEMINI_CHAT_TIMEOUT", 0.1)
    providers.gemini.side_effect = hang
    providers.router.return_value = completion("Ответ")
    assert await gpt.ask_gpt("Вопрос") == "Ответ"
    assert genai.Client.call_args.kwargs["http_options"].timeout == 10_000
    genai.Client.return_value.close.assert_called_once()
    genai.Client.return_value.aio.__aexit__.assert_awaited_once()
    openai.AsyncOpenAI.return_value.__aexit__.assert_awaited_once()
    assert openai.AsyncOpenAI.call_args.kwargs["max_retries"] == 0
    assert 0 < providers.router.call_args.kwargs["timeout"] <= gpt.ROUTER_CHAT_TIMEOUT / 2


async def test_no_retry_on_quota_error(providers):
    error = RuntimeError()
    error.status_code = 429
    providers.router.side_effect = error
    providers.legacy.return_value = "Ответ"
    assert await gpt.ask_gpt("Вопрос") == "Ответ"
    providers.router.assert_awaited_once()


async def test_deadline_prevents_starting_another_provider(providers, monkeypatch):
    async def slow(*args, **kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(gpt, "ask_gemini", slow)
    monkeypatch.setattr(gpt, "CHAT_TIMEOUT", 0.02)
    with pytest.raises(RuntimeError, match="All AI providers failed"):
        await gpt.ask_gpt("Вопрос")
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()


async def test_no_chat_backlog_and_cancellation_releases_slot(providers):
    started = asyncio.Event()

    async def slow(**kwargs):
        started.set()
        await asyncio.Event().wait()

    providers.gemini.side_effect = slow
    owner = asyncio.create_task(gpt.ask_gpt("Первый"))
    async with asyncio.timeout(3):
        await started.wait()
    results = await asyncio.gather(*(gpt.ask_gpt(str(i)) for i in range(20)), return_exceptions=True)
    assert all(isinstance(result, gpt.ChatBusy) for result in results)
    providers.gemini.assert_awaited_once()
    owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    providers.gemini.side_effect = None
    providers.gemini.return_value = SimpleNamespace(text="Ответ")
    assert await gpt.ask_gpt("Следующий") == "Ответ"


async def test_abandoned_worker_keeps_slot_until_sync_call_returns(providers):
    started = threading.Event()
    release = threading.Event()

    def blocking(**kwargs):
        started.set()
        release.wait(3)
        return "Ответ"

    providers.legacy.side_effect = blocking
    task = asyncio.create_task(gpt._legacy("system", "question"))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await gpt._legacy("system", "other") is None
        providers.legacy.assert_called_once()
    finally:
        release.set()
        if await asyncio.to_thread(gpt._legacy_slot.acquire, True, 2):
            gpt._legacy_slot.release()


async def test_background_deadline_returns_none(providers, monkeypatch):
    async def slow(**kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(gpt, "BACKGROUND_TIMEOUT", 0.05)
    providers.gemini.side_effect = slow
    assert await gpt.generate_short_description(SUMMARY) is None
    providers.router.assert_not_called()
    providers.legacy.assert_not_called()
