"""Helix calls shared by lottery, rewards and 7TV."""
from __future__ import annotations

import aiohttp

from config.web import get_backend_settings
from services import twitch_http


class TwitchVipError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class TwitchVipApi:
    """Small Helix client using only the broadcaster's streamer token."""

    def __init__(self, token: str):
        settings = get_backend_settings()
        if not settings.twitch_client_id:
            raise TwitchVipError("TWITCH_CLIENT_ID/CLIENT_ID is not configured")
        self.client_id = settings.twitch_client_id
        self.token = token
        self.base = "https://api.twitch.tv/helix"

    def _headers(self) -> dict[str, str]:
        return {
            "Client-Id": self.client_id,
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    async def _request(self, method: str, path: str, *, params=None, json=None, expected=(200,)):
        timeout = aiohttp.ClientTimeout(total=15)
        async with twitch_http.client() as client:
            async with client.request(
                method,
                f"{self.base}/{path.lstrip('/')}",
                headers=self._headers(),
                params=params,
                json=json,
                timeout=timeout,
            ) as response:
                body = await response.json(content_type=None)
                if response.status not in expected:
                    raise TwitchVipError(
                        f"Twitch {method} {path} returned HTTP {response.status}: {str(body)[:300]}",
                        response.status,
                    )
                return body

    async def list_rewards(self, broadcaster_id: str) -> list[dict]:
        body = await self._request(
            "GET",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id, "only_manageable_rewards": "true"},
        )
        return body.get("data") or []

    async def create_reward(
        self,
        broadcaster_id: str,
        title: str,
        cost: int,
        *,
        prompt: str | None = None,
        user_input_required: bool = False,
    ) -> dict:
        body = await self._request(
            "POST",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id},
            json={
                "title": title,
                "cost": cost,
                "prompt": prompt or "Награда механики «Воровство випок».",
                "is_enabled": True,
                "is_user_input_required": user_input_required,
                "should_redemptions_skip_request_queue": False,
                "background_color": "#9147FF",
            },
        )
        return (body.get("data") or [{}])[0]

    async def update_reward(
        self,
        broadcaster_id: str,
        reward_id: str,
        *,
        cost: int,
        paused: bool,
        prompt: str | None = None,
        user_input_required: bool | None = None,
    ) -> dict:
        payload = {
            "cost": cost,
            "is_paused": paused,
            "should_redemptions_skip_request_queue": False,
        }
        if prompt is not None:
            payload["prompt"] = prompt
        if user_input_required is not None:
            payload["is_user_input_required"] = user_input_required
        body = await self._request(
            "PATCH",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id, "id": reward_id},
            json=payload,
        )
        return (body.get("data") or [{}])[0]

    async def list_unfulfilled(self, broadcaster_id: str, reward_id: str) -> list[dict]:
        body = await self._request(
            "GET",
            "channel_points/custom_rewards/redemptions",
            params={
                "broadcaster_id": broadcaster_id,
                "reward_id": reward_id,
                "status": "UNFULFILLED",
                "first": "50",
            },
        )
        return body.get("data") or []

    async def update_redemption(self, broadcaster_id: str, reward_id: str, redemption_id: str, status: str):
        await self._request(
            "PATCH",
            "channel_points/custom_rewards/redemptions",
            params={
                "broadcaster_id": broadcaster_id,
                "reward_id": reward_id,
                "id": redemption_id,
            },
            json={"status": status},
        )

    async def list_vips(self, broadcaster_id: str) -> list[dict]:
        params = {"broadcaster_id": broadcaster_id, "first": 100}
        members = {}
        seen = set()
        while True:
            page = await self._request("GET", "channels/vips", params=dict(params))
            for row in page["data"]:
                members[row["user_id"]] = row
            cursor = page.get("pagination", {}).get("cursor")
            if not cursor:
                return list(members.values())
            if cursor in seen:
                raise TwitchVipError("Repeated VIP cursor")
            seen.add(cursor)
            params["after"] = cursor

    async def is_vip(self, broadcaster_id: str, user_id: str) -> bool:
        data = await self._request(
            "GET", "channels/vips",
            params={"broadcaster_id": broadcaster_id, "user_id": user_id},
        )
        return any(row["user_id"] == user_id for row in data["data"])

    async def add_vip(self, broadcaster_id: str, user_id: str) -> None:
        await self._request(
            "POST",
            "channels/vips",
            params={"broadcaster_id": broadcaster_id, "user_id": user_id},
            expected=(204,),
        )

    async def remove_vip(self, broadcaster_id: str, user_id: str) -> None:
        await self._request(
            "DELETE",
            "channels/vips",
            params={"broadcaster_id": broadcaster_id, "user_id": user_id},
            expected=(204,),
        )

    async def timeout(self, broadcaster_id: str, moderator_id: str, user_id: str, seconds: int) -> None:
        await self._request(
            "POST",
            "moderation/bans",
            params={"broadcaster_id": broadcaster_id, "moderator_id": moderator_id},
            json={"data": {"user_id": user_id, "duration": seconds, "reason": "Неудачная попытка украсть VIP"}},
        )
