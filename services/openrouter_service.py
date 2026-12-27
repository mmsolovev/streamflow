import asyncio
import os
import re
from importlib import import_module

from utils.logger import get_logger

logger = get_logger("services.openrouter")


SYSTEM_PROMPT = (
    "Отвечай на русском языке. Отвечай кратко и по существу, не более 150 символов. "
    "Не используй непристойные слова и запрещённые на Twitch выражения. "
    "Откажись отвечать, если вопрос касается политики или религии. "
    "Не начинай ответ с вводных фраз. Не повторяй вопрос пользователя. Не выдумывай факты. "
    "Не используй Markdown. Если информация может быть устаревшей, укажи это."
)

DESCRIPTION_SYSTEM_PROMPT = (
    "Ты — опытный копирайтер, специализирующийся на кратких и интересных описаниях игр для русскоязычной аудитории. "
    "Твоя задача — пересказать англоязычное описание игры на русском языке, сохранив ключевые особенности и жанр. "
    "Описание должно быть лаконичным (не более 170 символов), увлекательным и написано живым языком. "
    "Не используй клише и канцеляризмы. Ответ должен содержать только сгенерированное описание, без лишних фраз. "
    "Вот примеры хороших описаний:\n"
    "Пример 1: 'Хардкорный лутер-шутер с элементами RPG. Исследуй аномальную зону, сражайся с мутантами и другими игроками, ищи артефакты и выживай.'\n"
    "Пример 2: 'Уютный симулятор жизни, где ты управляешь фермой, заводишь друзей и раскрываешь тайны маленького городка. Идеально для отдыха.'\n"
    "Пример 3: 'Динамичный рогалик, в котором ты — бог, сбежавший из подземного мира. Прорубайся через орды врагов, используя мифическое оружие и дары Олимпа.'"
)

TRANSLATION_SYSTEM_PROMPT = "Переведи текст видеоигры с английского на естественный русский. Сохрани смысл и факты. Верни только перевод без пояснений."

MODELS = [
    "google/gemma-4-26b-a4b-it:free",
    "openrouter/free",
]

# Free tier limits: ~20 req/min, slower inference, occasional 429s
FREE_MODEL_RATE_LIMIT_DELAY = 3.5
MAX_ATTEMPTS_PER_MODEL = 2
RETRY_DELAY = 2
REQUEST_TIMEOUT = 30

_DESCRIPTION_MAX_LENGTH = 170
_RE_CYRILLIC = re.compile(r"[а-яА-ЯёЁ]")


async def _client():
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OpenRouter is not configured")
    sdk = await asyncio.to_thread(import_module, "openai")
    return sdk.AsyncOpenAI(api_key=key, base_url="https://openrouter.ai/api/v1", max_retries=0)


async def _complete(client, model, system, prompt, *, timeout, tokens=250) -> str:
    async with asyncio.timeout(timeout):
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=tokens,
            temperature=0.4 if tokens == 1200 else 0.7,
            timeout=timeout,
        )
    return (response.choices[0].message.content or "").strip()


async def ask_openrouter(prompt: str, *, timeout: float = REQUEST_TIMEOUT) -> str:
    """Try each chat model once, reserving time for the remaining models."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    async with asyncio.timeout_at(deadline), await _client() as client:
        for index, model in enumerate(MODELS):
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            try:
                answer = await _complete(
                    client, model, SYSTEM_PROMPT, prompt,
                    timeout=remaining / (len(MODELS) - index),
                )
                if answer:
                    return answer
            except Exception as exc:
                logger.warning("Chat model %s failed: %s", model, type(exc).__name__)
                if getattr(exc, "status_code", None) in (401, 403, 429):
                    break
    raise RuntimeError("OpenRouter chat failed")


async def _background(prompt: str, *, translate: bool) -> str | None:
    system = TRANSLATION_SYSTEM_PROMPT if translate else DESCRIPTION_SYSTEM_PROMPT
    attempts = 1 if translate else MAX_ATTEMPTS_PER_MODEL
    async with await _client() as client:
        for index, model in enumerate(MODELS):
            for attempt in range(1, attempts + 1):
                try:
                    text = await _complete(
                        client, model, system, prompt, timeout=REQUEST_TIMEOUT,
                        tokens=1200 if translate else 250,
                    )
                    text = " ".join(text.split())
                    if text and _RE_CYRILLIC.search(text):
                        if translate or (
                            len(text) <= _DESCRIPTION_MAX_LENGTH
                            and not any(marker in text.casefold() for marker in ("отказ", "не могу"))
                        ):
                            return text
                except Exception as exc:
                    logger.warning("Background model %s failed: %s", model, type(exc).__name__)
                    if getattr(exc, "status_code", None) in (401, 403, 429):
                        return None
                if attempt < attempts:
                    await asyncio.sleep(RETRY_DELAY * attempt)
            if not translate and index + 1 < len(MODELS):
                await asyncio.sleep(FREE_MODEL_RATE_LIMIT_DELAY)
    return None


async def generate_short_description(english_summary: str, game_title: str | None = None) -> str | None:
    if not isinstance(english_summary, str) or len(english_summary.strip()) < 10:
        return None
    title = game_title.strip() if isinstance(game_title, str) and game_title.strip() else "не указано"
    prompt = f"Название игры: {title}\nАнглийское описание: {english_summary.strip()}"
    return await _background(prompt, translate=False)


async def translate_description_to_russian(english_summary: str) -> str | None:
    if not isinstance(english_summary, str) or len(english_summary.strip()) < 2:
        return None
    return await _background(english_summary.strip(), translate=True)
