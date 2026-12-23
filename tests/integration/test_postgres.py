from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from backend.repositories.streams import _vods_map, add_stream_participant, remove_stream_participant
from database.db import Base
from database.models import Stream, StreamRecording, Tag, User, UserProfile, stream_tags


async def test_clean_install_reaches_head(pg_session):
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    result = await pg_session.execute(text("SELECT version_num FROM alembic_version"))
    assert result.scalar_one() == head
    assert await pg_session.scalar(text("SELECT count(*) FROM games")) == 0


async def test_migrations_create_mapped_columns(pg_session):
    columns = await pg_session.execute(text(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
    ))
    expected = {(table.name, col.name) for table in Base.metadata.tables.values() for col in table.columns}
    assert not (expected - set(columns))


async def test_vods_filter_and_order(pg_session):
    stream = Stream(external_id="live")
    other = Stream(external_id="other")
    pg_session.add_all([stream, other])
    await pg_session.flush()
    for owner, source, available, video in [
        (stream, "twitch", True, "3"),
        (stream, "twitch", False, "2"),
        (stream, "youtube", True, "4"),
        (other, "twitch", True, "5"),
        (stream, "twitch", True, "1"),
    ]:
        pg_session.add(StreamRecording(
            stream_id=owner.id, source=source, is_available=available,
            url=f"https://example.org/{video}",
        ))
    await pg_session.commit()
    assert await _vods_map(pg_session, [stream.id]) == {
        stream.id: ["https://example.org/3", "https://example.org/1"]
    }


@pytest.mark.parametrize("case,code", [
    ("duplicate", "23505"),
    ("orphan", "23503"),
    ("invalid_role", "23514"),
])
async def test_constraints_and_rollback(pg_session, case, code):
    pg_session.add(Stream(external_id="live"))
    await pg_session.commit()
    invalid = {
        "duplicate": Stream(external_id="live"),
        "orphan": StreamRecording(stream_id=-1, source="twitch", url="https://example.org/1"),
        "invalid_role": User(twitch_user_id="42", role="invalid"),
    }
    pg_session.add(invalid[case])
    with pytest.raises(IntegrityError) as error:
        await pg_session.flush()
    assert error.value.orig.sqlstate == code
    await pg_session.rollback()
    assert await pg_session.scalar(text("SELECT count(*) FROM streams WHERE external_id='live'")) == 1


async def test_participant_commits_and_coop_tag(pg_session):
    stream = Stream(external_id="live")
    users = [User(twitch_user_id=str(i), profiles=[UserProfile(login=f"guest{i}")])
             for i in (1, 2)]
    pg_session.add_all([stream, *users])
    tag = await pg_session.scalar(select(Tag).filter_by(name="Кооп", tag_type="stream"))
    if tag is None:
        tag = Tag(name="Кооп", tag_type="stream")
        pg_session.add(tag)
    await pg_session.flush()
    tags = select(stream_tags.c.tag_id).where(stream_tags.c.stream_id == stream.id)
    assert await add_stream_participant(pg_session, stream.id, "unknown") is None
    for login in (" GUEST1 ", "guest1", "guest2"):
        participant = await add_stream_participant(pg_session, stream.id, login)
        assert participant["login"] == login.strip().lower()
    assert await remove_stream_participant(pg_session, stream.id, users[0].id)
    assert not await remove_stream_participant(pg_session, stream.id, users[0].id)
    assert (await pg_session.scalars(tags)).all() == [tag.id]
    assert await remove_stream_participant(pg_session, stream.id, users[1].id)
    assert (await pg_session.scalars(tags)).all() == []
