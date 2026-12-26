from twitchio.ext import commands

from services.authz_service import Capability, resolve_actor
from services.command_registry import register_command
from services.gpt_service import ChatBusy, ask_gpt
from utils.cooldowns import check_cooldown
from utils.delays import human_delay, with_reply_delay


def setup(bot):

    register_command(
        "gpt",
        "!gpt [вопрос] — задать короткий вопрос нейронке и получить короткий ответ",
        "mod"
    )

    @commands.command(name="gpt")
    async def gpt_command(ctx, *, question: str = None):

        actor = await resolve_actor(
            twitch_user_id=getattr(ctx.author, "id", None),
            login=ctx.author.name,
        )
        if not actor.can_command(Capability.ADMIN_COMMANDS):
            return

        question = (question or "").strip()
        if not question:    # проверяем есть ли тело вопроса
            await ctx.send("MrDestructoid Используй: !gpt <текст>")
            return

        if len(question) > 200:    # проверяем длину вопроса
            await ctx.send("MrDestructoid Вопрос слишком длинный")
            return

        if "http://" in question.lower() or "https://" in question.lower():    # проверяем, что нет ссылок
            await ctx.send("MrDestructoid Ссылки запрещены")
            return

        if not check_cooldown(ctx, "вопрос", 20):    # проверяем кулдаун
            return

        try:
            answer = await with_reply_delay(ask_gpt(question), human_delay)
        except ChatBusy:
            answer = "GPT занят, попробуйте позже"
        except Exception:
            answer = "GPT временно недоступен"

        answer = (answer or "").strip().replace("\n", " ") or "Я не знаю ответа"
        if len(answer) > 150:
            answer = answer[:147] + "..."
        await ctx.send(f"MrDestructoid {answer}")

    bot.add_command(gpt_command)
