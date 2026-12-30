"""Local fixtures for comparing 7TV aliases and holiday variants."""
from datetime import datetime

from backend.routers.seventv import catalog

ACTIVE = "000000000000000000000001"
WINTER = "000000000000000000000002"


def emote(number, name, icon, *tags):
    return {"id": f"{number:024d}", "alias": name, "defaultName": name, "preview": icon, "tags": tags}


class DemoCatalog:
    active = [
        emote(1, "peepoHappy", "😄", "happy"), emote(2, "Pog", "😲", "wow"),
        emote(3, "KEKW", "😂"), emote(4, "catJam", "😸", "cat"),
        emote(5, "Coffee", "☕"), emote(6, "Heart", "💜"),
        emote(7, "Sleep", "😴"), emote(8, "Hype", "🥳"),
    ]
    winter = [
        {**active[0], "alias": "PeepoHappy"}, active[1], emote(9, "KEKW", "🤣"),
        emote(10, "catJamChristmas", "🎅", "christmas", "catjam"),
        emote(11, "Snow", "❄️", "christmas"), emote(12, "Gift", "🎁", "christmas"),
        emote(13, "Tree", "🎄", "christmas"), emote(14, "SantaHype", "🧑‍🎄", "christmas", "hype"),
    ]

    async def streamer_sets(self, twitch_id):
        return [
            dict(id=ACTIVE, name="Sandbox", owner="SandboxStreamer", count=len(self.active)),
            dict(id=WINTER, name="Зимний набор", owner="SandboxStreamer", count=len(self.winter)),
        ]

    async def history(self, twitch_id, page):
        events = [
            dict(id="rename", kind="rename", old_alias="HappyCat", alias="catJam", created_at=datetime(2026, 6, 12, 12)),
            dict(id="add", kind="add", old_alias=None, alias="HappyCat", created_at=datetime(2026, 6, 11, 12)),
        ]
        return dict(items=[dict(**event, set_id=ACTIVE, emote_id=self.active[3]["id"])
                          for event in events] if page == 1 else [], has_more=False, switches=[
                              dict(id="winter", created_at=datetime(2020, 1, 1), old_set_id=ACTIVE, new_set_id=WINTER),
                              dict(id="spring", created_at=datetime(2020, 2, 1), old_set_id=WINTER, new_set_id=ACTIVE),
                          ])

    async def active_id(self, twitch_id):
        return ACTIVE

    async def read_set(self, set_id):
        if set_id == ACTIVE:
            return dict(id=ACTIVE, name="Sandbox", capacity=100, items=self.active)
        if set_id == WINTER:
            return dict(id=WINTER, name="Зимний набор", capacity=100, items=self.winter)

    async def search(self, tag, query, page):
        items = [item for item in self.winter if tag in item["tags"]
                 and query.casefold() in item["defaultName"].casefold()]
        return dict(items=items, totalCount=len(items), pageCount=1)


def mount(app):
    app.dependency_overrides[catalog] = DemoCatalog


async def populate_history():
    from services.seventv_history import sync_history

    await sync_history("990000002", DemoCatalog())
