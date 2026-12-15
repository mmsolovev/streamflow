from twitchio.ext import commands

from services.chatter_presence_service import find_last_seen, format_last_seen
from services.command_registry import register_command
from utils.args import clean_text
from utils.cooldowns import check_user_cooldown


def setup(bot):
    register_command(
        "видел",
        "!видел [никнейм] — когда пользователь в последний раз был замечен в чате Tabula",
        "all",
        aliases=["seen"],
    )

    @commands.command(name="видел", aliases=("seen",))
    async def seen_command(ctx, *, login: str | None = None):
        if not check_user_cooldown(ctx, "видел", 2):
            return

        login = clean_text(login)
        if not login:
            await ctx.send("Использование: !видел <никнейм>")
            return

        seen_at = await find_last_seen(login)
        if seen_at is None:
            await ctx.send(f"Пользователь {login} ещё не был замечен на канале Tabula.")
            return

        await ctx.send(
            f"Пользователь {login} был замечен на канале Tabula "
            f"{format_last_seen(seen_at)}"
        )

    bot.add_command(seen_command)
