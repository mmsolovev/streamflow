"""AI provider facade: Gemini first, then OpenRouter, then legacy g4f."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from functools import wraps

from services.gemini_service import CHAT_SYSTEM_PROMPT, DESCRIPTION_SYSTEM_PROMPT, ask_gemini
from utils.logger import get_logger

logger = get_logger("services.gpt")

GPT_TIMEOUT = 30
_DESCRIPTION_MAX_LENGTH = 170
_RE_CYRILLIC = re.compile(r"[а-яА-ЯёЁ]")


def _is_likely_russian(text: str) -> bool:
    return bool(_RE_CYRILLIC.search(text))


def _valid_description(text: str | None) -> str | None:
    if not text:
        return None
    normalized = " ".join(text.split())
    if len(normalized) > _DESCRIPTION_MAX_LENGTH or not _is_likely_russian(normalized):
        return None
    if any(marker in normalized.casefold() for marker in ("отказ", "не могу", "не могу помочь")):
        return None
    return normalized


CHAT_TIMEOUT = 15.0
GEMINI_CHAT_TIMEOUT = 6.0
ROUTER_CHAT_TIMEOUT = 5.0
LEGACY_CHAT_TIMEOUT = 4.0
BACKGROUND_TIMEOUT = 90.0
_legacy_slot = threading.BoundedSemaphore(1)
_active_chats: set[asyncio.AbstractEventLoop] = set()


class ChatBusy(RuntimeError):
    pass


def _legacy_create(*, deadline, **kwargs):
    from g4f import ChatCompletion

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    return ChatCompletion.create(timeout=remaining, **kwargs)


async def _legacy(system: str, prompt: str, *, timeout: float = GPT_TIMEOUT) -> str | None:
    deadline = time.monotonic() + timeout

    def request():
        # Cancellation cannot stop a running thread. Keep the slot until it returns.
        if not _legacy_slot.acquire(blocking=False):
            return None
        try:
            return _legacy_create(
                deadline=deadline, model="",
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            )
        finally:
            _legacy_slot.release()

    try:
        async with asyncio.timeout(timeout):
            answer = await asyncio.to_thread(request)
            return " ".join(answer.split()) if answer else None
    except Exception as exc:
        logger.warning("g4f request failed: %s", type(exc).__name__)
        return None


async def _router_chat(prompt, *, timeout):
    from services.openrouter_service import ask_openrouter

    return await ask_openrouter(prompt, timeout=timeout)


async def _legacy_chat(prompt, *, timeout):
    return await _legacy(CHAT_SYSTEM_PROMPT, prompt, timeout=timeout)


async def ask_gpt(prompt: str) -> str:
    """Allow one interactive generation per bot loop, without a backlog."""
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("Empty prompt")
    loop = asyncio.get_running_loop()
    if loop in _active_chats:
        raise ChatBusy("Chat generation in progress")
    _active_chats.add(loop)
    started = loop.time()
    deadline = started + CHAT_TIMEOUT
    try:
        for name, provider, cap in (
            ("gemini", ask_gemini, GEMINI_CHAT_TIMEOUT),
            ("openrouter", _router_chat, ROUTER_CHAT_TIMEOUT),
            ("g4f", _legacy_chat, LEGACY_CHAT_TIMEOUT),
        ):
            budget = min(cap, deadline - loop.time())
            if budget <= 0:
                break
            try:
                async with asyncio.timeout(budget):
                    answer = await provider(prompt, timeout=budget)
                if answer and answer.strip():
                    logger.info("GPT provider=%s elapsed_ms=%.0f", name, (loop.time() - started) * 1000)
                    return answer.strip()
            except Exception as exc:
                logger.warning(
                    "GPT provider=%s error=%s elapsed_ms=%.0f",
                    name, type(exc).__name__, (loop.time() - started) * 1000,
                )
        raise RuntimeError("All AI providers failed")
    finally:
        _active_chats.discard(loop)


def _background_limit(func):
    @wraps(func)
    async def limited(*args, **kwargs):
        try:
            async with asyncio.timeout(BACKGROUND_TIMEOUT):
                return await func(*args, **kwargs)
        except TimeoutError:
            logger.warning("Background generation timed out")
            return None

    return limited


async def _generate_description_with_g4f(summary: str, title: str | None) -> str | None:
    game_title = title.strip() if isinstance(title, str) and title.strip() else "не указано"
    prompt = f"Название игры: {game_title}\nАнглийское описание: {summary.strip()}"
    return _valid_description(await _legacy(DESCRIPTION_SYSTEM_PROMPT, prompt))


@_background_limit
async def generate_short_description(text: str, game_title: str | None = None) -> str | None:
    """Generate a short Russian description: Gemini -> OpenRouter -> g4f."""
    if not isinstance(text, str) or len(text.strip()) < 10:
        return None

    from services.gemini_service import generate_short_description as gemini_generate
    answer = await gemini_generate(text, game_title)
    if answer:
        return answer

    try:
        from services.openrouter_service import generate_short_description as openrouter_generate
        answer = await openrouter_generate(text, game_title)
        if answer:
            return answer
    except Exception as exc:
        logger.warning("OpenRouter description generation failed, trying g4f: %s", type(exc).__name__)

    return await _generate_description_with_g4f(text, game_title)


@_background_limit
async def translate_description_to_russian(text: str) -> str | None:
    """Translate the full English IGDB summary without the short-description limit."""
    if not isinstance(text, str) or len(text.strip()) < 2:
        return None
    from services.gemini_service import translate_description_to_russian as gemini_translate
    answer = await gemini_translate(text)
    if answer:
        return answer
    try:
        from services.openrouter_service import translate_description_to_russian as openrouter_translate
        answer = await openrouter_translate(text)
        if answer:
            return answer
    except Exception as exc:
        logger.warning("OpenRouter translation failed, trying g4f: %s", type(exc).__name__)

    answer = await _legacy(
        "Переведи текст с английского на русский. Сохрани смысл и факты. Верни только перевод.",
        text.strip(),
    )
    return answer if answer and _is_likely_russian(answer) else None
