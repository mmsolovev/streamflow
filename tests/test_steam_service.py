from unittest.mock import AsyncMock

import pytest

from services import steam_service as steam


@pytest.mark.parametrize("activity, expected", [
    ({"gameid": "440", "gameextrainfo": "Team Fortress 2"}, steam.SteamGame("440", "Team Fortress 2")),
    ({}, None),
])
async def test_current_game_reads_only_requested_profile(monkeypatch, activity, expected):
    steam_id = "76561198123258445"
    read = AsyncMock(return_value={"response": {"players": [{"steamid": steam_id, **activity}]}})
    monkeypatch.setattr(steam, "_read", read)
    http = object()

    assert await steam.get_current_game(http, steam_id, "test-key") == expected
    read.assert_awaited_once_with(
        http, "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/",
        {"steamids": steam_id}, api_key="test-key",
    )


async def test_private_wishlist_is_not_interpreted_as_empty(monkeypatch):
    monkeypatch.setattr(steam, "_read", AsyncMock(return_value={"response": {}}))
    with pytest.raises(steam.SteamServiceError, match="unavailable or private"):
        await steam.get_wishlist(object(), "76561198123258445")
