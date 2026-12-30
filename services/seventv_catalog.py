"""7TV catalog reads. Channel point rewards use their own configured set."""
from datetime import UTC, datetime

from services.seventv_service import SevenTvApi, SevenTvError


class Catalog(SevenTvApi):
    def __init__(self):
        super().__init__("")

    async def streamer_sets(self, twitch_id: str) -> list[dict]:
        data = await self._request("""
            query StreamerSets($channel: String!) {
              users { userByConnection(platform: TWITCH, platformId: $channel) {
                id mainConnection { platformUsername }
                emoteSets {
                  id name owner { id }
                  emotes(page: 1, perPage: 1) { totalCount }
                }
              } }
            }
        """, {"channel": twitch_id})
        user = data["users"]["userByConnection"]
        if not user:
            return []
        owner = (user.get("mainConnection") or {}).get("platformUsername")
        sets = [
            dict(id=item["id"], name=item["name"], owner=owner, count=item["emotes"]["totalCount"])
            for item in user["emoteSets"] if (item.get("owner") or {}).get("id") == user["id"]
        ]
        return sorted(sets, key=lambda row: row["name"].casefold())

    async def history(self, twitch_id: str, page: int) -> dict:
        data = await self._request("""
            query History($channel: String!, $page: Int!) {
              users { userByConnection(platform: TWITCH, platformId: $channel) {
                events(page: $page, perPage: 100) {
                  id createdAt data {
                    ... on EventUserDataChangeActiveEmoteSet { oldEmoteSetId newEmoteSetId }
                  }
                }
                relatedEvents(page: $page, perPage: 100) {
                  ... on EmoteSetEvent {
                    id targetId createdAt
                    data {
                      __typename
                      ... on EventEmoteSetDataAddEmote { addedEmoteId alias }
                      ... on EventEmoteSetDataRemoveEmote { removedEmoteId }
                      ... on EventEmoteSetDataRenameEmote { renamedEmoteId oldAlias newAlias }
                    }
                  }
                }
              } }
            }
        """, {"channel": twitch_id, "page": page})
        user = data["users"]["userByConnection"]
        if not user:
            raise SevenTvError("No 7TV profile")
        events = user["relatedEvents"]
        actions = {
            "EventEmoteSetDataAddEmote": ("add", "addedEmoteId"),
            "EventEmoteSetDataRemoveEmote": ("remove", "removedEmoteId"),
            "EventEmoteSetDataRenameEmote": ("rename", "renamedEmoteId"),
        }
        items = []
        for event in events:
            payload = event.get("data") or {}
            action = actions.get(payload.get("__typename"))
            if action:
                kind, key = action
                created = datetime.fromisoformat(event["createdAt"]).astimezone(UTC)
                items.append(dict(
                    id=event["id"], set_id=event["targetId"], emote_id=payload[key],
                    kind=kind, created_at=created.replace(tzinfo=None),
                    old_alias=payload.get("oldAlias"), alias=payload.get("newAlias") or payload.get("alias"),
                ))
        profile = user["events"]
        switches = [
            dict(id=row["id"], created_at=datetime.fromisoformat(row["createdAt"]).astimezone(UTC).replace(tzinfo=None),
                 old_set_id=row["data"]["oldEmoteSetId"], new_set_id=row["data"]["newEmoteSetId"])
            for row in profile if "newEmoteSetId" in row["data"]
        ]
        return dict(items=items, switches=switches, has_more=max(len(events), len(profile)) == 100)

    async def active_id(self, twitch_id: str) -> str | None:
        data = await self._request("""
            query Active($channel: String!) {
              users { userByConnection(platform: TWITCH, platformId: $channel) {
                style { activeEmoteSetId }
              } }
            }
        """, {"channel": twitch_id})
        user = data["users"]["userByConnection"]
        return user["style"]["activeEmoteSetId"] if user else None

    async def read_set(self, set_id: str) -> dict | None:
        items = []
        page = 1
        while True:
            data = await self._request("""
                query Collection($id: Id!, $page: Int!) {
                  emoteSets { emoteSet(id: $id) {
                    id name capacity
                    emotes(page: $page, perPage: 1000) {
                      pageCount totalCount
                      items { alias addedAt emote { id defaultName tags } }
                    }
                  } }
                }
            """, {"id": set_id, "page": page})
            result = data["emoteSets"]["emoteSet"]
            if not result:
                return None
            batch = result["emotes"]
            for row in batch["items"]:
                added = datetime.fromisoformat(row["addedAt"]).astimezone(UTC).replace(tzinfo=None)
                items.append({**row["emote"], "alias": row["alias"], "added_at": added})
            if page >= batch["pageCount"]:
                if len(items) != batch["totalCount"]:
                    raise SevenTvError("Incomplete set")
                return {"id": result["id"], "name": result["name"],
                        "capacity": result["capacity"], "items": items}
            if not batch["items"] or page >= 100:
                raise SevenTvError("Incomplete set")
            page += 1

    async def search(self, tag: str, query: str, page: int) -> dict:
        data = await self._request("""
            query Theme($tags: [String!]!, $query: String, $page: Int!) {
              emotes { search(tags: {match: ALL, tags: $tags}, query: $query,
                sort: {sortBy: TOP_ALL_TIME, order: DESCENDING},
                filters: {nsfw: false}, page: $page, perPage: 100) {
                  totalCount pageCount items { id defaultName tags }
              } }
            }
        """, {"tags": [tag], "query": query or None, "page": page})
        result = data["emotes"]["search"]
        return {**result, "items": [{**item, "alias": item["defaultName"]} for item in result["items"]]}
