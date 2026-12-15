from twitchio.ext import commands

from services.command_registry import register_command


def setup(bot):
    register_command(
        "билд",
        "!билд — ссылка на текущий билд в Path of Exile 2",
        "all",
        aliases=["build"],
    )

    @commands.command(name="билд", aliases=["build"])
    async def build_command(ctx):
        await ctx.reply(
            "Текущий билд "
            "https://maxroll.gg/poe2/build-guides/eviscerate-master-at-arms-build-guide"
        )

    bot.add_command(build_command)
