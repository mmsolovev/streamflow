"""Count actual driver calls, without a running API or a Google connection."""
import asyncio
from contextlib import contextmanager
from datetime import datetime
from time import perf_counter

from fastapi import FastAPI
import httpx
import pytest
from sqlalchemy import event

from backend.routers.lotto import router
from database.models import (
    BotCommand, BotCommandAlias, Game, GameStats, LottoRound, LottoTicket, Stream, StreamGame,
    StreamRecording, Tag, User, UserProfile, game_tags, streamers_on_stream,
)
from pipeline.delivery import sheets_commands, sheets_games, sheets_recommendations, sheets_releases, sheets_streams
from pipeline.load import load_recommendations as rec
from services.lotto_service import advance, register, ticket_values
from services.lotto_vip import decide
from .test_etl_sheets import spreadsheet, table


@contextmanager
def selects(engine):
    reads = []

    def count(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            reads.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        yield reads
    finally:
        event.remove(engine, "before_cursor_execute", count)


@pytest.mark.parametrize("publish,year", [
    (sheets_games.sync_games, 2020),
    (sheets_recommendations.sync_recommendations_safe, 2020),
    (sheets_releases.sync_releases_safe, 2099),
])
async def test_export_cost(pg_session, spreadsheet, publish, year):
    stream = Stream(title="Live", started_at=datetime(2026, 1, 1), duration_minutes=90)
    pg_session.add(stream)
    await pg_session.flush()
    for i in range(100):
        game = await rec.create_game_with_igdb(
            pg_session, name=f"Game {i}", release_date=datetime(year, 1, 1),
        )
        if publish is sheets_games.sync_games:
            pg_session.add_all([
                StreamGame(stream_id=stream.id, game_id=game.id, position=i),
                GameStats(game_id=game.id, streams_count=1, duration_minutes=90, synced_at=stream.started_at),
            ])
        else:
            await rec.add_recommendation(pg_session, game, "viewer")
    await pg_session.commit()
    with selects(pg_session.get_bind()) as reads:
        start = perf_counter()
        await publish()
        print("COST", publish.__name__, len(reads), round(1000 * (perf_counter() - start)), "ms")
    assert len(table(spreadsheet)) == 100
    assert len(reads) <= (2 if publish is sheets_games.sync_games else 3)


@pytest.mark.parametrize("commands", [True, False])
async def test_catalog_cost(pg_session, spreadsheet, commands):
    if commands:
        items = [BotCommand(name=f"cmd{i:03}", description="desc") for i in range(100)]
        pg_session.add_all(items)
        await pg_session.flush()
        pg_session.add_all([BotCommandAlias(command_id=items[0].id, alias=a) for a in ("z", "a")])
        publish = sheets_commands.sync_commands
    else:
        items = [Stream(title=f"Live{i}", started_at=datetime(2026, 1, 1)) for i in range(100)]
        user, game = User(), Game(name="Inside")
        pg_session.add_all([user, game, *items])
        await pg_session.flush()
        pg_session.add_all([StreamGame(stream_id=item.id, game_id=game.id, position=0) for item in items])
        pg_session.add_all([
            UserProfile(user_id=user.id, display_name="Alice", is_current=True),
            UserProfile(user_id=user.id, display_name="Former", is_current=False),
            StreamRecording(stream_id=items[0].id, source="twitch", url="https://example.org/old", is_available=False),
            StreamRecording(stream_id=items[0].id, source="twitch", url="https://example.org/live"),
        ])
        await pg_session.execute(streamers_on_stream.insert().values(stream_id=items[0].id, streamer_id=user.id))
        publish = sheets_streams.sync_streams
    await pg_session.commit()
    with selects(pg_session.get_bind()) as reads:
        await publish()
        print("COST", publish.__name__, len(reads))
    assert len(reads) == 1
    rows = table(spreadsheet)
    if commands:
        assert len(rows) == 101 and rows[1][3] == {"stringValue": "!a, !z"}
    else:
        assert len(rows) == 100
        row, = [r for r in rows if r[2] == {"stringValue": "Live0"}]
        assert row[3] == {"stringValue": "Inside"}
        assert "https://example.org/live" in row[4]["formulaValue"]
        assert row[11] == {"stringValue": "Alice"}


async def test_lotto_cost(pg_sessions):
    async with pg_sessions() as db:
        game = LottoRound(status="open", draws=[], opened_at=datetime(2026, 1, 1))
        db.add(game)
        await db.flush()
        db.add_all([LottoTicket(**ticket_values(game.id, str(i), f"Viewer{i}")) for i in range(500)])
        await db.commit()
        engine = db.get_bind()
    app = FastAPI()
    app.include_router(router)
    path = "/interactive/lotto"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        initial = await client.get(path)
        assert len(initial.json()["tickets"]) == 500
        headers = {"If-None-Match": initial.headers.get("etag", "")}
        with selects(engine) as reads:
            start = perf_counter()
            responses = await asyncio.gather(*(client.get(path, headers=headers) for _ in range(100)))
            print("COST lotto", len(reads), sum(len(r.content) for r in responses), "bytes",
                  round(1000 * (perf_counter() - start)), "ms")
        assert all(r.status_code == 304 and not r.content for r in responses)
        assert len(reads) == 1
        assert "lotto_tickets.numbers" not in reads[0]

        async with pg_sessions() as db:
            await register(db, "new", "Late")
        changed = await client.get(path, headers=headers)
        assert changed.status_code == 200 and len(changed.json()["tickets"]) == 501
        headers = {"If-None-Match": changed.headers["etag"]}
        async with pg_sessions() as db:
            await advance(db, "start", game.id, 0)
            playing = await client.get(path, headers=headers)
            assert playing.json()["status"] == "playing"
            await advance(db, "draw", game.id, 0)
            drawn = await client.get(path, headers={"If-None-Match": playing.headers["etag"]})
            assert len(drawn.json()["draws"]) == 1
            await advance(db, "cancel", game.id, 1)
            cancelled = await client.get(path, headers={"If-None-Match": drawn.headers["etag"]})
            assert cancelled.json()["status"] == "cancelled" and not cancelled.json()["tickets"]


async def test_lotto_history_cursor_and_external_vip_change(pg_sessions):
    now = datetime(2026, 1, 1)
    async with pg_sessions() as db:
        for i in range(22):
            game = LottoRound(status="finished", draws=[1, 2, 3, 4], opened_at=now, finished_at=now)
            db.add(game)
            await db.flush()
            ticket = LottoTicket(round_id=game.id, twitch_id=str(i), name=f"Viewer{i}",
                                 numbers=list(range(1, 9)), won=True, vip_status="review")
            db.add(ticket)
        await db.commit()
    app = FastAPI()
    app.include_router(router)
    path = "/interactive/lotto"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        initial = await client.get(path)
        page = initial.json()
        assert len(page["history"]) == 20
        more = (await client.get(path + "/history", params={"before": page["next_before"]})).json()
        assert more["next_before"] is None
        assert [r["name"] for r in page["history"] + more["history"]] == [
            f"Viewer{i}" for i in reversed(range(22))
        ]
        async with pg_sessions() as db:
            await decide(db, ticket.id, 0, "manual")
        updated = await client.get(path, headers={"If-None-Match": initial.headers["etag"]})
        assert updated.json()["history"][0]["vip_status"] == "manual"


async def test_export_tags_do_not_multiply_votes(pg_session, spreadsheet):
    game = await rec.create_game_with_igdb(pg_session, name="Test", release_date=datetime(2020, 1, 1))
    for user in ("tabula", "twitch"):
        await rec.add_recommendation(pg_session, game, user)
    for name, kind, short in [("PC (Microsoft Windows)", "platform", "PC"),
                              ("Xbox", "platform", None), ("Adventure", "genre", "Adv"),
                              ("Action", "genre", None)]:
        tag = Tag(name=name, tag_type=kind, abbreviation=short)
        pg_session.add(tag)
        await pg_session.flush()
        await pg_session.execute(game_tags.insert().values(game_id=game.id, tag_id=tag.id))
    await pg_session.commit()
    await sheets_recommendations.sync_recommendations_safe()
    row, = table(spreadsheet)
    assert row[1] == {"numberValue": 2}
    assert row[5] == {"stringValue": "PC | Action, Adv"}
    assert row[8] == {"stringValue": "Tabula, Twitch"}
