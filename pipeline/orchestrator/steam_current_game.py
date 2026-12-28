"""Read the configured Steam profile's visible current game on demand."""

import asyncio

import aiohttp

from config import settings
from services.steam_service import SteamServiceError, get_current_game


async def main() -> int:
    if not settings.STEAM_ACCOUNT_ID:
        print("STEAM_ACCOUNT_ID is not configured")
        return 1
    try:
        async with aiohttp.ClientSession() as http:
            game = await get_current_game(http, settings.STEAM_ACCOUNT_ID, settings.STEAM_WEB_API_KEY)
    except SteamServiceError as exc:
        print(exc)
        return 1
    print(f"{game.name} ({game.game_id})" if game else "Steam does not show an active game")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
