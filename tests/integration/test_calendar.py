from datetime import datetime

from backend.repositories.calendar import list_events
from backend.repositories.releases import list_releases
from database.models import Game, GameMetadataIGDB, Stream, User, game_recommendations


async def test_calendar_boundaries_and_old_release_link(pg_session):
    start, end = datetime(2020, 2, 1), datetime(2020, 3, 1)
    users = [User(twitch_user_id=str(i)) for i in (1, 2)]
    game = Game(name="Leap Day")
    other = Game(name="Outside recommendations")
    pg_session.add_all([*users, game, other, Stream(started_at=start), Stream(started_at=end)])
    await pg_session.flush()
    for item in (game, other):
        pg_session.add(GameMetadataIGDB(game_id=item.id, igdb_id=str(item.id),
                                        release_date=datetime(2020, 2, 29)))
    await pg_session.execute(game_recommendations.insert(),
                             [dict(user_id=user.id, game_id=game.id) for user in users])
    await pg_session.flush()
    events = await list_events(pg_session, start, end)
    assert [(e.kind, e.starts_at) for e in events] == [
        ("streams", start), ("releases", datetime(2020, 2, 29))
    ]
    options = dict(streamer_id=users[0].id, limit=10, offset=0)
    assert (await list_releases(pg_session, **options))[0] == []
    rows = (await list_releases(pg_session, game_id=events[1].id, **options))[0]
    assert [row["name"] for row in rows] == ["Leap Day"]
