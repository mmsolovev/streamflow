"""Import archived Twitch chat text logs into PostgreSQL.

The legacy files contain timestamps and nicknames, but not Twitch message or
user IDs. The importer therefore:

* uses a deterministic synthetic message ID for idempotent re-runs;
* resolves users through every profile stored in ``user_profiles``;
* optionally resolves still-existing logins through Twitch Helix;
* keeps unresolved historical logins as separate users instead of guessing;
* links a message to a stream when its timestamp falls inside that stream;
* updates ``stream_chat_participants`` for linked messages.

Examples::

    python -m pipeline.orchestrator.import_chat_logs \
        --channel-alias tabula_russia=tabula
    python -m pipeline.orchestrator.import_chat_logs --dry-run
    python -m pipeline.orchestrator.import_chat_logs --timezone UTC

The files are assumed to contain local time. The default timezone is the
project's ``TWITCHTRACKER_TIMEZONE`` (normally Europe/Moscow); override it if
the archive was written in UTC.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

import aiohttp
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

import config.settings as settings
from database.db import AsyncSessionLocal
from database.models import ChatMessage, Stream, StreamChatParticipant, User, UserProfile
from services.user_service import (
    get_or_create_user_by_login,
    get_or_create_user_by_twitch_id,
    get_or_create_users_bulk,
)

log = logging.getLogger("chat.import_archive")

LINE_RE = re.compile(
    r"^\[(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]"
    r"\s+#(?P<channel>\S+)\s+(?P<login>[^:\s]+):(?: ?(?P<message>.*))?$"
)


@dataclass(frozen=True, slots=True)
class ArchivedMessage:
    source: str
    line_number: int
    channel: str
    login: str
    message: str
    created_at: datetime
    synthetic_id: str


@dataclass(frozen=True, slots=True)
class StreamWindow:
    id: int
    started_at: datetime
    ended_at: datetime | None


@dataclass(slots=True)
class ImportStats:
    files: int = 0
    lines: int = 0
    parsed: int = 0
    malformed: int = 0
    skipped_channel: int = 0
    skipped_empty: int = 0
    inserted: int = 0
    would_insert: int = 0
    updated: int = 0
    would_update: int = 0
    linked_to_stream: int = 0
    batches: int = 0


def parse_channel_aliases(values: Iterable[str], *, primary: str) -> dict[str, str]:
    """Parse ``old_login=current_login`` values case-insensitively."""
    aliases = {primary.casefold(): primary}
    for value in values:
        if "=" not in value:
            raise ValueError(f"Invalid --channel-alias {value!r}; expected old=new")
        old, new = (part.strip() for part in value.split("=", 1))
        if not old or not new:
            raise ValueError(f"Invalid --channel-alias {value!r}; expected old=new")
        aliases[old.casefold()] = new
    return aliases


def synthetic_message_id(
    source: str, line_number: int, _raw_line: str | None = None
) -> str:
    """Return a stable ID without pretending it is a Twitch message ID.

    The text is deliberately not part of the key: editing a line in an old
    archive must update the existing database row instead of creating a new
    one.
    """
    digest = hashlib.sha256(f"{source}\0{line_number}".encode("utf-8")).hexdigest()
    return f"archive:{digest}"


def parse_line(
    raw_line: str,
    *,
    source: str,
    line_number: int,
    local_timezone: ZoneInfo,
) -> ArchivedMessage | None:
    """Parse one legacy line and convert its local time to naive UTC."""
    raw_line = raw_line.rstrip("\r\n")
    match = LINE_RE.match(raw_line)
    if match is None:
        return None

    local_time = datetime.strptime(match.group("timestamp"), "%Y-%m-%d %H:%M:%S")
    created_at = local_time.replace(tzinfo=local_timezone).astimezone(timezone.utc)
    message = match.group("message") or ""
    return ArchivedMessage(
        source=source,
        line_number=line_number,
        channel=match.group("channel"),
        login=match.group("login"),
        message=message,
        created_at=created_at.replace(tzinfo=None),
        synthetic_id=synthetic_message_id(source, line_number, raw_line),
    )


def iter_file(
    path: Path,
    *,
    local_timezone: ZoneInfo,
    accepted_channels: dict[str, str],
    stats: ImportStats,
) -> Iterable[ArchivedMessage]:
    """Yield valid messages without loading a complete file into memory."""
    source = path.as_posix()
    stats.files += 1
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            stats.lines += 1
            parsed = parse_line(
                raw_line,
                source=source,
                line_number=line_number,
                local_timezone=local_timezone,
            )
            if parsed is None:
                stats.malformed += 1
                continue
            if parsed.channel.casefold() not in accepted_channels:
                stats.skipped_channel += 1
                continue
            if not parsed.message:
                stats.skipped_empty += 1
                continue
            stats.parsed += 1
            yield parsed


async def load_stream_windows(session) -> list[StreamWindow]:
    result = await session.execute(
        select(Stream.id, Stream.started_at, Stream.ended_at)
        .where(Stream.started_at.is_not(None))
        .order_by(Stream.started_at)
    )
    return [
        StreamWindow(int(stream_id), started_at, ended_at)
        for stream_id, started_at, ended_at in result.all()
    ]


def stream_for_timestamp(
    created_at: datetime, windows: list[StreamWindow]
) -> int | None:
    """Find the newest stream containing a chat timestamp."""
    match: StreamWindow | None = None
    for window in windows:
        if window.started_at > created_at:
            break
        if window.ended_at is None or created_at <= window.ended_at:
            match = window
    return match.id if match else None


async def load_profile_map(session) -> dict[str, User]:
    """Load all known current and historical login -> user mappings."""
    result = await session.execute(
        select(UserProfile.login, UserProfile.is_current, User)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.login.is_not(None))
    )
    mapping: dict[str, User] = {}
    priorities: dict[str, tuple[bool, bool]] = {}
    for login, is_current, user in result.all():
        key = str(login).casefold()
        priority = (bool(is_current), bool(user.twitch_user_id))
        if key not in mapping or priority > priorities[key]:
            mapping[key] = user
            priorities[key] = priority
    return mapping


async def resolve_streamer(session, *, primary_login: str, dry_run: bool) -> User | None:
    owner_id = (settings.OWNER_TWITCH_USER_ID or "").strip()
    if owner_id:
        user = (
            await session.execute(select(User).where(User.twitch_user_id == owner_id))
        ).scalar_one_or_none()
        if user is not None:
            return user
        if not dry_run:
            return await get_or_create_user_by_twitch_id(
                session,
                twitch_user_id=owner_id,
                login=primary_login,
                display_name=primary_login,
            )

    result = await session.execute(
        select(User)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(
            func.lower(UserProfile.login) == primary_login.casefold(),
            UserProfile.is_current.is_(True),
        )
        .limit(1)
    )
    user = result.scalar_one_or_none()
    if user is not None or dry_run:
        return user
    return await get_or_create_user_by_login(session, primary_login)


async def resolve_users(
    session,
    logins: set[str],
    *,
    profile_map: dict[str, User],
    twitch_cache: dict[str, tuple[str, str, str]],
    http: aiohttp.ClientSession | None,
) -> dict[str, User]:
    """Resolve a batch, preserving historical profiles and stable IDs."""
    result = {
        login.casefold(): profile_map[login.casefold()]
        for login in logins
        if login.casefold() in profile_map
    }
    unresolved = [login for login in logins if login.casefold() not in result]

    if unresolved and http is not None:
        for offset in range(0, len(unresolved), 100):
            batch = unresolved[offset : offset + 100]
            params = [("login", login) for login in batch]
            headers = {
                "Client-ID": settings.CLIENT_ID or "",
                "Authorization": f"Bearer {settings.TWITCH_ACCESS_TOKEN}",
            }
            try:
                async with http.get(
                    "https://api.twitch.tv/helix/users",
                    headers=headers,
                    params=params,
                ) as response:
                    if response.status != 200:
                        log.warning("Twitch users lookup returned HTTP %s", response.status)
                        break
                    payload = await response.json()
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                log.warning("Twitch users lookup failed: %s", exc)
                break

            identities = []
            for row in payload.get("data") or []:
                twitch_id = str(row.get("id") or "").strip()
                login = str(row.get("login") or "").strip()
                if not twitch_id or not login:
                    continue
                display_name = str(row.get("display_name") or login)
                twitch_cache[login.casefold()] = (twitch_id, login, display_name)
                identities.append((twitch_id, login, display_name))

            if identities:
                users = await get_or_create_users_bulk(session, identities)
                for twitch_id, login, _display_name in identities:
                    user = users.get(twitch_id) or users.get(login)
                    if user is not None:
                        result[login.casefold()] = user
                        profile_map[login.casefold()] = user

    for login in unresolved:
        key = login.casefold()
        if key in result:
            continue
        user = await get_or_create_user_by_login(session, login)
        result[key] = user
        profile_map[key] = user
    return result


async def upsert_batch(
    session,
    messages: list[ArchivedMessage],
    *,
    streamer_id: int,
    canonical_channel: str,
    windows: list[StreamWindow],
    profile_map: dict[str, User],
    twitch_cache: dict[str, tuple[str, str, str]],
    http: aiohttp.ClientSession | None,
    stats: ImportStats,
    dry_run: bool,
) -> None:
    logins = {message.login for message in messages}
    users = await resolve_users(
        session,
        logins,
        profile_map=profile_map,
        twitch_cache=twitch_cache,
        http=http,
    )
    rows = []
    for message in messages:
        user = users.get(message.login.casefold())
        if user is None or user.id is None:
            continue
        stream_id = stream_for_timestamp(message.created_at, windows)
        rows.append(
            {
                "user_id": int(user.id),
                "streamer_id": int(streamer_id),
                "message": message.message,
                "twitch_message_id": message.synthetic_id,
                "stream_id": stream_id,
                "channel_login": canonical_channel,
                "is_command": message.message.lstrip().startswith("!"),
                "reply_parent_message_id": None,
                "created_at": message.created_at,
            }
        )
        if stream_id is not None:
            stats.linked_to_stream += 1

    if not rows:
        return

    # First look for rows written by the live logger. They have real Twitch
    # message IDs, so the archive's stable synthetic ID cannot detect them.
    # A unique (user, timestamp) match is safe; multiple messages in the same
    # second remain untouched rather than being guessed incorrectly.
    created_values = {row["created_at"] for row in rows}
    user_values = {row["user_id"] for row in rows}
    current_result = await session.execute(
        select(ChatMessage).where(
            ChatMessage.channel_login == canonical_channel,
            ChatMessage.created_at.in_(created_values),
            ChatMessage.user_id.in_(user_values),
        )
    )
    current_by_key: dict[tuple[int, datetime], list[ChatMessage]] = {}
    for current in current_result.scalars().all():
        if str(current.twitch_message_id or "").startswith("archive:"):
            continue
        key = (int(current.user_id), current.created_at)
        current_by_key.setdefault(key, []).append(current)

    archive_rows: list[dict] = []
    affected_pairs: set[tuple[int, int]] = set()
    for row in rows:
        candidates = current_by_key.get((row["user_id"], row["created_at"]), [])
        exact = [candidate for candidate in candidates if candidate.message == row["message"]]
        current = exact[0] if len(exact) == 1 else candidates[0] if len(candidates) == 1 else None
        if current is not None:
            if current.stream_id is not None:
                affected_pairs.add((int(current.stream_id), int(current.user_id)))
            current.user_id = row["user_id"]
            current.streamer_id = row["streamer_id"]
            current.message = row["message"]
            current.stream_id = row["stream_id"]
            current.channel_login = row["channel_login"]
            current.is_command = row["is_command"]
            current.reply_parent_message_id = row["reply_parent_message_id"]
            current.created_at = row["created_at"]
            current.deleted_at = None
            if current.stream_id is not None:
                affected_pairs.add((int(current.stream_id), int(current.user_id)))
            if dry_run:
                stats.would_update += 1
            else:
                stats.updated += 1
            continue
        archive_rows.append(row)

    if dry_run:
        stats.would_insert += len(archive_rows)
        return

    archive_ids = [row["twitch_message_id"] for row in archive_rows]
    existing_result = await session.execute(
        select(ChatMessage).where(ChatMessage.twitch_message_id.in_(archive_ids))
    ) if archive_ids else None
    existing_by_id = {
        str(message.twitch_message_id): message
        for message in (existing_result.scalars().all() if existing_result else [])
    }

    for row in archive_rows:
        existing = existing_by_id.get(row["twitch_message_id"])
        if existing is None:
            session.add(ChatMessage(**row))
            stats.inserted += 1
        else:
            if existing.stream_id is not None:
                affected_pairs.add((int(existing.stream_id), int(existing.user_id)))
            existing.user_id = row["user_id"]
            existing.streamer_id = row["streamer_id"]
            existing.message = row["message"]
            existing.stream_id = row["stream_id"]
            existing.channel_login = row["channel_login"]
            existing.is_command = row["is_command"]
            existing.reply_parent_message_id = row["reply_parent_message_id"]
            existing.created_at = row["created_at"]
            existing.deleted_at = None
            stats.updated += 1
        if row["stream_id"] is not None:
            affected_pairs.add((int(row["stream_id"]), int(row["user_id"])))

    await session.flush()
    await reconcile_participants(session, affected_pairs)


async def reconcile_participants(session, pairs: set[tuple[int, int]]) -> None:
    """Recalculate affected participant rows instead of incrementing counts.

    Recalculation is important here: an idempotent archive re-run must not add
    the same messages to ``messages_count`` a second time.
    """
    if not pairs:
        return
    stream_ids = {stream_id for stream_id, _user_id in pairs}
    user_ids = {user_id for _stream_id, user_id in pairs}
    result = await session.execute(
        select(
            ChatMessage.stream_id,
            ChatMessage.user_id,
            func.min(ChatMessage.created_at),
            func.max(ChatMessage.created_at),
            func.count(ChatMessage.id),
        )
        .where(
            ChatMessage.stream_id.in_(stream_ids),
            ChatMessage.user_id.in_(user_ids),
        )
        .group_by(ChatMessage.stream_id, ChatMessage.user_id)
    )
    aggregates = {
        (int(stream_id), int(user_id)): {
            "stream_id": int(stream_id),
            "user_id": int(user_id),
            "first_message_at": first_message_at,
            "last_message_at": last_message_at,
            "messages_count": int(messages_count),
        }
        for stream_id, user_id, first_message_at, last_message_at, messages_count in result.all()
    }
    for pair in pairs:
        aggregate = aggregates.get(pair)
        if aggregate is None:
            await session.execute(
                delete(StreamChatParticipant).where(
                    StreamChatParticipant.stream_id == pair[0],
                    StreamChatParticipant.user_id == pair[1],
                )
            )
            continue
        participant_insert = pg_insert(StreamChatParticipant).values(aggregate)
        participant_insert = participant_insert.on_conflict_do_update(
            constraint="uq_stream_chat_participants_stream_user",
            set_={
                "first_message_at": participant_insert.excluded.first_message_at,
                "last_message_at": participant_insert.excluded.last_message_at,
                "messages_count": participant_insert.excluded.messages_count,
            },
        )
        await session.execute(participant_insert)


async def run(args: argparse.Namespace) -> ImportStats:
    primary = (settings.TWITCH_PRIMARY_CHANNEL or settings.TWITCH_CHANNEL or "").strip()
    if not primary:
        raise RuntimeError("TWITCH_PRIMARY_CHANNEL or TWITCH_CHANNEL is required")
    aliases = parse_channel_aliases(args.channel_alias, primary=primary)
    local_timezone = ZoneInfo(args.timezone)
    root = Path(args.path)
    files = sorted(root.glob(args.pattern)) if root.is_dir() else [root]
    files = [path for path in files if path.is_file()]
    if not files:
        raise FileNotFoundError(f"No chat log files found at {root!s} with pattern {args.pattern!r}")

    stats = ImportStats()
    twitch_cache: dict[str, tuple[str, str, str]] = {}
    async with AsyncSessionLocal() as session:
        streamer = await resolve_streamer(session, primary_login=primary, dry_run=args.dry_run)
        if streamer is None and not args.dry_run:
            raise RuntimeError(
                f"Cannot resolve streamer {primary!r}; set OWNER_TWITCH_USER_ID or run without --dry-run"
            )
        streamer_id = int(streamer.id) if streamer is not None else 0
        windows = await load_stream_windows(session)
        profile_map = await load_profile_map(session)
        http_context = (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
            if args.lookup_twitch and settings.CLIENT_ID and settings.TWITCH_ACCESS_TOKEN
            else None
        )
        try:
            batch: list[ArchivedMessage] = []
            for path in files:
                file_parsed_before = stats.parsed
                for message in iter_file(
                    path,
                    local_timezone=local_timezone,
                    accepted_channels=aliases,
                    stats=stats,
                ):
                    batch.append(message)
                    if len(batch) >= args.batch_size:
                        stats.batches += 1
                        await upsert_batch(
                            session,
                            batch,
                            streamer_id=streamer_id,
                            canonical_channel=primary,
                            windows=windows,
                            profile_map=profile_map,
                            twitch_cache=twitch_cache,
                            http=http_context,
                            stats=stats,
                            dry_run=args.dry_run,
                        )
                        batch.clear()
                        if not args.dry_run:
                            await session.commit()
                if batch:
                    stats.batches += 1
                    await upsert_batch(
                        session,
                        batch,
                        streamer_id=streamer_id,
                        canonical_channel=primary,
                        windows=windows,
                        profile_map=profile_map,
                        twitch_cache=twitch_cache,
                        http=http_context,
                        stats=stats,
                        dry_run=args.dry_run,
                    )
                    batch.clear()
                    if not args.dry_run:
                        await session.commit()
                log.info(
                    "Imported %s: parsed=%d (+%d), malformed=%d, inserted=%d, would_insert=%d",
                    path.name,
                    stats.parsed,
                    stats.parsed - file_parsed_before,
                    stats.malformed,
                    stats.inserted,
                    stats.would_insert,
                )
        finally:
            if http_context is not None:
                await http_context.close()
    return stats


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        default="storage/logs/twitch_logs",
        help="directory or one file with archived chat logs",
    )
    parser.add_argument("--pattern", default="*.txt", help="file pattern for --path directory")
    parser.add_argument(
        "--channel-alias",
        action="append",
        default=[],
        help="old_channel=current_channel; can be repeated",
    )
    parser.add_argument(
        "--timezone",
        default=settings.TWITCHTRACKER_TIMEZONE,
        help="timezone used by timestamps in files (default: project timezone)",
    )
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument(
        "--lookup-twitch",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="resolve currently existing logins through Twitch Helix (default: yes)",
    )
    parser.add_argument("--dry-run", action="store_true", help="parse and resolve without database writes")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be positive")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    stats = asyncio.run(run(args))
    log.info(
        "Chat archive import completed: files=%d lines=%d parsed=%d inserted=%d would_insert=%d "
        "updated=%d would_update=%d linked_to_stream=%d malformed=%d skipped_channel=%d skipped_empty=%d",
        stats.files,
        stats.lines,
        stats.parsed,
        stats.inserted,
        stats.would_insert,
        stats.updated,
        stats.would_update,
        stats.linked_to_stream,
        stats.malformed,
        stats.skipped_channel,
        stats.skipped_empty,
    )


if __name__ == "__main__":
    main()
