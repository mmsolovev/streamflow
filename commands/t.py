from twitchio.ext import commands

from services.command_registry import register_command
from services.gemini_service import GeminiServiceError, translate_chat_message
from services.reply_layout_service import MAX_MESSAGE_LENGTH, extract_reply_message_data
from utils.cooldowns import check_cooldown
from utils.delays import human_delay, with_reply_delay
from utils.logger import get_logger

logger = get_logger("commands.t")


def setup(bot):
    register_command(
        "t",
        "!t — перевести сообщение на русский через Gemini (ответом на сообщение)",
        "all",
    )

    @commands.command(name="t")
    async def translate_reply_command(ctx):
        if not check_cooldown(ctx, "t", 3):
            return

        _, author, body = extract_reply_message_data(ctx.message)
        if not body or not body.strip():
            await ctx.send("MrDestructoid Используй !t ответом на сообщение")
            return

        try:
            translated = await with_reply_delay(translate_chat_message(body), human_delay)
        except GeminiServiceError as exc:
            logger.warning("%s", exc)
            await ctx.send("MrDestructoid Перевод временно недоступен")
            return

        prefix = f"Перевод Gemini · {author}: "
        text = " ".join(translated.split())
        available = MAX_MESSAGE_LENGTH - len(prefix)
        if len(text) > available:
            text = text[: available - 3].rstrip() + "..."
        await ctx.send(prefix + text)

    bot.add_command(translate_reply_command)
