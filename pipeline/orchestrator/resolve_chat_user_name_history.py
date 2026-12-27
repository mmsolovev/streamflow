"""Attach archived chat identities to current Twitch users.

The old approach queried ttv.tools by legacy login. That cannot work when the
old login no longer exists. This orchestrator does the reverse:

1. select current DB users that already have a Twitch ID and a current login;
2. ask ttv.tools for the history of that current login;
3. find legacy profiles with those historical logins;
4. require the legacy user's chat-message dates to overlap the historical
   name interval;
5. merge only unambiguous matches into the already-known Twitch user.

The ttv.tools responses are requested sequentially, cached locally, and 404 is
treated as an expected "no history in the provider" result. Twitch Helix is
not needed for identity resolution because the current user and its immutable
Twitch ID already come from the database.

Examples::

    python -m pipeline.orchestrator.resolve_chat_user_name_history --dry-run
    python -m pipeline.orchestrator.resolve_chat_user_name_history \
        --limit 100 --after-user-id 0
    python -m pipeline.orchestrator.resolve_chat_user_name_history --auto
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import aiohttp
from sqlalchemy import func, select, update

from database.db import AsyncSessionLocal
from database.models import (
    ChannelChatterPresence,
    ChatMessage,
    CommandUsageLog,
    StreamChatParticipant,
    User,
    UserProfile,
)

log = logging.getLogger("chat.resolve_name_history")

TTV_NAME_HISTORY_URL = "https://ttv.tools/api/namehistory/{}"
DEFAULT_CACHE_PATH = Path("storage/cache/ttv_name_history.json")
DEFAULT_STATE_PATH = Path("storage/cache/ttv_name_history_state.json")


@dataclass(frozen=True, slots=True)
class CurrentUser:
    user_id: int
    twitch_user_id: str
    login: str


@dataclass(frozen=True, slots=True)
class LegacyIdentity:
    user_id: int
    login: str
    first_message_at: datetime
    last_message_at: datetime


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    login: str
    first_at: datetime
    last_at: datetime


@dataclass(slots=True)
class ResolveStats:
    current_users: int = 0
    legacy_identities: int = 0
    cache_hits: int = 0
    ttv_requests: int = 0
    ttv_no_history: int = 0
    ttv_bad_requests: int = 0
    ttv_failures: int = 0
    histories_with_aliases: int = 0
    alias_date_matches: int = 0
    no_date_overlap: int = 0
    ambiguous_conflicts: int = 0
    dry_run_merges: int = 0
    merged: int = 0
    processed_users: int = 0
    last_processed_user_id: int | None = None
    completed: bool = True


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def normalize_history(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("data") or payload.get("history") or []
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def parse_history(payload: Any, *, current_login: str) -> list[HistoryEntry]:
    entries: list[HistoryEntry] = []
    for row in normalize_history(payload):
        login = str(row.get("user_login") or row.get("login") or "").strip()
        first_at = _parse_datetime(row.get("first_timestamp"))
        last_at = _parse_datetime(row.get("last_timestamp"))
        if not login:
            continue
        first_at = first_at or last_at
        last_at = last_at or first_at
        if first_at is None or last_at is None:
            continue
        if last_at < first_at:
            first_at, last_at = last_at, first_at
        if login.casefold() == current_login.casefold():
            continue
        entries.append(HistoryEntry(login, first_at, last_at))
    return entries


def load_cache(path: Path) -> dict[str, dict[str, Any]]:
    # Recover the fixed-name temporary file left by versions before the
    # per-process atomic writer was introduced, when it is newer and valid.
    candidates = [path, path.with_suffix(path.suffix + ".tmp")]
    candidates = [candidate for candidate in candidates if candidate.exists()]
    candidates.sort(key=lambda candidate: candidate.stat().st_mtime, reverse=True)
    for candidate in candidates:
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if isinstance(entries, dict):
            if candidate != path:
                log.warning("Recovered name-history cache from temporary file: %s", candidate)
            return entries
    return {}


def _save_json_atomically(path: Path, payload: dict[str, Any], *, label: str) -> None:
    """Write a JSON state file without colliding with another process on Windows.

    ``Path.with_suffix('.tmp')`` gives every process the same temporary name.
    A second running instance can overwrite that file, and Windows may reject
    the subsequent ``replace``.  A unique temporary file plus a short retry
    also tolerates antivirus/indexer locks on the destination.  Cache/state
    persistence is best-effort: a transient lock must not abort a long pass.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        for attempt in range(5):
            try:
                os.replace(temporary, path)
                temporary = None
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.2 * (attempt + 1))
    except OSError as exc:
        log.warning("Could not save %s %s: %s", label, path, exc)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                log.debug("Could not remove temporary %s file %s", label, temporary)


def save_cache(path: Path, entries: dict[str, dict[str, Any]]) -> None:
    _save_json_atomically(
        path,
        {"version": 2, "entries": entries},
        label="name-history cache",
    )


def load_cursor_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("Could not read cursor state file: %s", path)
        return {}
    return payload if isinstance(payload, dict) else {}


def save_cursor_state(
    path: Path,
    *,
    next_after_user_id: int,
    completed: bool,
) -> None:
    _save_json_atomically(
        path,
        {
            "version": 1,
            "next_after_user_id": next_after_user_id,
            "completed": completed,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        label="name-history cursor",
    )


def cached_history(
    entries: dict[str, dict[str, Any]], login: str, *, ttl_days: int
) -> tuple[bool, Any, bool]:
    entry = entries.get(login.casefold())
    if not isinstance(entry, dict):
        return False, None, False
    fetched_at = _parse_datetime(entry.get("fetched_at"))
    if fetched_at is None:
        return False, None, False
    age = datetime.now(timezone.utc).replace(tzinfo=None) - fetched_at
    if age > timedelta(days=ttl_days):
        return False, None, False
    return True, entry.get("data"), entry.get("status") == "not_found"


async def fetch_name_history(
    http: aiohttp.ClientSession,
    login: str,
    *,
    cache: dict[str, dict[str, Any]],
    cache_path: Path,
    cache_ttl_days: int,
    delay_seconds: float,
    retries: int,
    stats: ResolveStats,
) -> tuple[Any | None, bool]:
    hit, payload, no_history = cached_history(
        cache, login, ttl_days=cache_ttl_days
    )
    if hit:
        stats.cache_hits += 1
        if no_history:
            stats.ttv_no_history += 1
        return payload, no_history

    if delay_seconds > 0:
        await asyncio.sleep(delay_seconds)
    url = TTV_NAME_HISTORY_URL.format(quote(login, safe=""))
    for attempt in range(retries + 1):
        stats.ttv_requests += 1
        try:
            async with http.get(
                url,
                headers={"User-Agent": "streamflow-chat-history-import/2.0"},
            ) as response:
                if response.status == 429:
                    retry_after = response.headers.get("Retry-After")
                    wait_seconds = float(retry_after) if retry_after else 2**attempt
                    await asyncio.sleep(min(max(wait_seconds, 1.0), 60.0))
                    continue
                if response.status == 404:
                    stats.ttv_no_history += 1
                    cache[login.casefold()] = {
                        "fetched_at": datetime.now(timezone.utc).isoformat(),
                        "status": "not_found",
                        "data": [],
                    }
                    save_cache(cache_path, cache)
                    return [], True
                if response.status == 400:
                    # A malformed/unsupported login is not a transient outage.
                    # Cache it as an empty history so --auto can advance its
                    # cursor instead of retrying the same batch forever.
                    stats.ttv_bad_requests += 1
                    log.warning(
                        "ttv.tools returned HTTP 400 for current login=%s; "
                        "caching empty history",
                        login,
                    )
                    cache[login.casefold()] = {
                        "fetched_at": datetime.now(timezone.utc).isoformat(),
                        "status": "bad_request",
                        "data": [],
                    }
                    save_cache(cache_path, cache)
                    return [], False
                if response.status != 200:
                    stats.ttv_failures += 1
                    log.warning(
                        "ttv.tools returned HTTP %s for current login=%s",
                        response.status,
                        login,
                    )
                    return None, False
                payload = await response.json()
                cache[login.casefold()] = {
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "status": "ok",
                    "data": payload,
                }
                save_cache(cache_path, cache)
                return payload, False
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            if attempt >= retries:
                stats.ttv_failures += 1
                log.warning(
                    "ttv.tools request failed for current login=%s: %s", login, exc
                )
                return None, False
            await asyncio.sleep(min(2**attempt, 30))
    return None, False


async def load_current_users(
    session, *, after_user_id: int, limit: int | None
) -> list[CurrentUser]:
    statement = (
        select(User.id, User.twitch_user_id, UserProfile.login)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(
            User.twitch_user_id.is_not(None),
            UserProfile.is_current.is_(True),
            UserProfile.login.is_not(None),
            User.id > after_user_id,
        )
        .order_by(User.id)
    )
    if limit is not None:
        statement = statement.limit(limit)
    result = await session.execute(statement)
    return [
        CurrentUser(int(user_id), str(twitch_id), str(login))
        for user_id, twitch_id, login in result.all()
    ]


async def load_legacy_identities(session) -> dict[str, list[LegacyIdentity]]:
    result = await session.execute(
        select(
            User.id,
            UserProfile.login,
            func.min(ChatMessage.created_at),
            func.max(ChatMessage.created_at),
        )
        .join(UserProfile, UserProfile.user_id == User.id)
        .join(ChatMessage, ChatMessage.user_id == User.id)
        .where(
            User.twitch_user_id.is_(None),
            UserProfile.login.is_not(None),
            UserProfile.is_current.is_(True),
        )
        .group_by(User.id, UserProfile.login)
    )
    result_map: dict[str, list[LegacyIdentity]] = {}
    for user_id, login, first_at, last_at in result.all():
        identity = LegacyIdentity(int(user_id), str(login), first_at, last_at)
        result_map.setdefault(identity.login.casefold(), []).append(identity)
    return result_map


def dates_overlap(legacy: LegacyIdentity, entry: HistoryEntry) -> bool:
    return (
        legacy.first_message_at <= entry.last_at
        and legacy.last_message_at >= entry.first_at
    )


async def merge_chat_identity(session, *, legacy_id: int, canonical_id: int) -> None:
    """Move chat-domain data and historical profiles to the known user."""
    if legacy_id == canonical_id:
        return

    legacy_participants = (
        await session.execute(
            select(StreamChatParticipant).where(
                StreamChatParticipant.user_id == legacy_id
            )
        )
    ).scalars().all()
    for legacy_participant in legacy_participants:
        canonical_participant = (
            await session.execute(
                select(StreamChatParticipant).where(
                    StreamChatParticipant.stream_id == legacy_participant.stream_id,
                    StreamChatParticipant.user_id == canonical_id,
                )
            )
        ).scalar_one_or_none()
        if canonical_participant is None:
            legacy_participant.user_id = canonical_id
            continue
        values = [
            value
            for value in (
                canonical_participant.first_message_at,
                legacy_participant.first_message_at,
            )
            if value is not None
        ]
        if values:
            canonical_participant.first_message_at = min(values)
        values = [
            value
            for value in (
                canonical_participant.last_message_at,
                legacy_participant.last_message_at,
            )
            if value is not None
        ]
        if values:
            canonical_participant.last_message_at = max(values)
        canonical_participant.messages_count += legacy_participant.messages_count
        await session.delete(legacy_participant)

    await session.execute(
        update(ChatMessage)
        .where(ChatMessage.user_id == legacy_id)
        .values(user_id=canonical_id)
    )
    await session.execute(
        update(CommandUsageLog)
        .where(CommandUsageLog.user_id == legacy_id)
        .values(user_id=canonical_id)
    )

    legacy_presence = (
        await session.execute(
            select(ChannelChatterPresence).where(
                ChannelChatterPresence.user_id == legacy_id
            )
        )
    ).scalars().all()
    for legacy_row in legacy_presence:
        canonical_row = (
            await session.execute(
                select(ChannelChatterPresence).where(
                    ChannelChatterPresence.broadcaster_twitch_id
                    == legacy_row.broadcaster_twitch_id,
                    ChannelChatterPresence.user_id == canonical_id,
                )
            )
        ).scalar_one_or_none()
        if canonical_row is None:
            legacy_row.user_id = canonical_id
            continue
        canonical_row.first_seen_at = min(
            canonical_row.first_seen_at, legacy_row.first_seen_at
        )
        canonical_row.last_seen_at = max(
            canonical_row.last_seen_at, legacy_row.last_seen_at
        )
        canonical_row.updated_at = max(canonical_row.updated_at, legacy_row.updated_at)
        await session.delete(legacy_row)

    profiles = (
        await session.execute(
            select(UserProfile).where(UserProfile.user_id == legacy_id)
        )
    ).scalars().all()
    for profile in profiles:
        profile.user_id = canonical_id
        profile.is_current = False


async def resolve(args: argparse.Namespace) -> ResolveStats:
    stats = ResolveStats()
    cache_path = Path(args.cache)
    cache = load_cache(cache_path)
    timeout = aiohttp.ClientTimeout(total=args.timeout_seconds)

    async with AsyncSessionLocal() as session, aiohttp.ClientSession(timeout=timeout) as http:
        current_users = await load_current_users(
            session,
            after_user_id=args.after_user_id,
            limit=None if args.limit == 0 else args.limit,
        )
        legacy_by_login = await load_legacy_identities(session)
        stats.current_users = len(current_users)
        stats.legacy_identities = sum(len(rows) for rows in legacy_by_login.values())
        if current_users:
            log.info(
                "Selected current Twitch users: count=%d, user_id_range=%d..%d; legacy identities=%d",
                len(current_users),
                current_users[0].user_id,
                current_users[-1].user_id,
                stats.legacy_identities,
            )

        proposals: dict[int, set[int]] = {}
        proposal_logins: dict[tuple[int, int], str] = {}
        consecutive_failures = 0
        for index, current in enumerate(current_users, start=1):
            payload, _no_history = await fetch_name_history(
                http,
                current.login,
                cache=cache,
                cache_path=cache_path,
                cache_ttl_days=args.cache_ttl_days,
                delay_seconds=args.delay_seconds,
                retries=args.retries,
                stats=stats,
            )
            if payload is None:
                consecutive_failures += 1
                log.warning(
                    "Name history progress: %d/%d, login=%s, request failed, consecutive_failures=%d",
                    index,
                    len(current_users),
                    current.login,
                    consecutive_failures,
                )
                if consecutive_failures >= args.max_consecutive_failures:
                    stats.completed = False
                    log.error(
                        "Stopping name history pass after %d consecutive network failures",
                        consecutive_failures,
                    )
                    break
                continue
            consecutive_failures = 0
            stats.processed_users += 1
            stats.last_processed_user_id = current.user_id
            entries = parse_history(payload, current_login=current.login)
            if entries:
                stats.histories_with_aliases += 1
            log.info(
                "Name history progress: %d/%d, login=%s, historical_aliases=%d",
                index,
                len(current_users),
                current.login,
                len(entries),
            )
            for entry in entries:
                legacy_rows = legacy_by_login.get(entry.login.casefold(), [])
                if not legacy_rows:
                    continue
                overlap_rows = [
                    legacy for legacy in legacy_rows if dates_overlap(legacy, entry)
                ]
                if not overlap_rows:
                    stats.no_date_overlap += len(legacy_rows)
                    continue
                stats.alias_date_matches += len(overlap_rows)
                for legacy in overlap_rows:
                    proposals.setdefault(legacy.user_id, set()).add(current.user_id)
                    proposal_logins[(legacy.user_id, current.user_id)] = entry.login

        current_by_id = {current.user_id: current for current in current_users}
        legacy_login_by_id = {
            identity.user_id: identity.login
            for identities in legacy_by_login.values()
            for identity in identities
        }
        for legacy_id, canonical_ids in proposals.items():
            if len(canonical_ids) != 1:
                stats.ambiguous_conflicts += 1
                log.warning(
                    "Skipping ambiguous legacy identity user_id=%s candidates=%s",
                    legacy_id,
                    sorted(canonical_ids),
                )
                continue
            canonical_id = next(iter(canonical_ids))
            current = current_by_id[canonical_id]
            legacy_login = proposal_logins[(legacy_id, canonical_id)]
            if args.dry_run:
                stats.dry_run_merges += 1
                log.info(
                    "Would merge legacy user_id=%s login=%s into current user_id=%s login=%s twitch_id=%s via alias=%s",
                    legacy_id,
                    legacy_login_by_id[legacy_id],
                    current.user_id,
                    current.login,
                    current.twitch_user_id,
                    legacy_login,
                )
                continue
            await merge_chat_identity(
                session,
                legacy_id=legacy_id,
                canonical_id=canonical_id,
            )
            await session.commit()
            stats.merged += 1
            log.info(
                "Merged legacy user_id=%s into current user_id=%s twitch_id=%s via alias=%s",
                legacy_id,
                current.user_id,
                current.twitch_user_id,
                legacy_login,
            )
        if stats.processed_users < len(current_users):
            stats.completed = False
    return stats


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", default=str(DEFAULT_CACHE_PATH))
    parser.add_argument("--cache-ttl-days", type=int, default=30)
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--timeout-seconds", type=float, default=15.0)
    parser.add_argument(
        "--max-consecutive-failures",
        type=int,
        default=5,
        help="stop when ttv.tools fails this many requests in a row",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="users per batch; 0 means all users after the cursor (not allowed with --auto)",
    )
    parser.add_argument("--after-user-id", type=int, default=0)
    parser.add_argument(
        "--auto",
        action="store_true",
        help="process batches and persist the cursor after each completed batch",
    )
    parser.add_argument(
        "--state",
        default=str(DEFAULT_STATE_PATH),
        help="JSON file used by --auto for the resumable cursor",
    )
    parser.add_argument(
        "--auto-retry-delay-seconds",
        type=float,
        default=60.0,
        help="delay before retrying an incomplete batch",
    )
    parser.add_argument(
        "--auto-max-retries",
        type=int,
        default=0,
        help="maximum retries for an incomplete batch; 0 means unlimited",
    )
    parser.add_argument(
        "--reset-cursor",
        action="store_true",
        help="ignore the saved --auto state and start at --after-user-id",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser


def log_stats(prefix: str, stats: ResolveStats) -> None:
    log.info(
        "%s: current_users=%d processed_users=%d legacy_identities=%d "
        "ttv_requests=%d cache_hits=%d ttv_no_history=%d ttv_bad_requests=%d "
        "ttv_failures=%d "
        "histories_with_aliases=%d alias_date_matches=%d no_date_overlap=%d "
        "ambiguous_conflicts=%d dry_run_merges=%d merged=%d complete=%s",
        prefix,
        stats.current_users,
        stats.processed_users,
        stats.legacy_identities,
        stats.ttv_requests,
        stats.cache_hits,
        stats.ttv_no_history,
        stats.ttv_bad_requests,
        stats.ttv_failures,
        stats.histories_with_aliases,
        stats.alias_date_matches,
        stats.no_date_overlap,
        stats.ambiguous_conflicts,
        stats.dry_run_merges,
        stats.merged,
        stats.completed,
    )


async def resolve_auto(args: argparse.Namespace) -> int:
    state_path = Path(args.state)
    state = load_cursor_state(state_path)
    if args.reset_cursor or args.after_user_id > 0:
        cursor = args.after_user_id
    elif not state.get("completed"):
        try:
            cursor = int(state.get("next_after_user_id") or 0)
        except (TypeError, ValueError):
            log.warning(
                "Invalid cursor in state file %s; starting from user_id=0",
                state_path,
            )
            cursor = 0
        log.info("Resuming automatic name-history pass after user_id=%d", cursor)
    else:
        cursor = args.after_user_id

    retries = 0
    while True:
        batch_args = argparse.Namespace(**vars(args))
        batch_args.auto = False
        batch_args.after_user_id = cursor
        stats = await resolve(batch_args)
        log_stats("Name history batch completed", stats)

        if stats.current_users == 0:
            save_cursor_state(
                state_path,
                next_after_user_id=cursor,
                completed=True,
            )
            log.info(
                "Automatic name history pass is complete at user_id=%d; state=%s",
                cursor,
                state_path,
            )
            return 0

        if not stats.completed:
            retries += 1
            if args.auto_max_retries and retries >= args.auto_max_retries:
                log.error(
                    "Automatic pass stopped after %d retries; cursor remains at user_id=%d",
                    retries,
                    cursor,
                )
                return 2
            log.warning(
                "Batch was not completed; cursor remains at user_id=%d. "
                "Retrying in %.1f seconds (attempt=%d)",
                cursor,
                args.auto_retry_delay_seconds,
                retries,
            )
            await asyncio.sleep(args.auto_retry_delay_seconds)
            continue

        retries = 0
        if stats.last_processed_user_id is None:
            log.error("Batch completed without a last processed user; stopping")
            return 2
        cursor = stats.last_processed_user_id
        save_cursor_state(
            state_path,
            next_after_user_id=cursor,
            completed=False,
        )
        log.info(
            "Automatic name history checkpoint saved: next after user_id=%d; state=%s",
            cursor,
            state_path,
        )


async def run(args: argparse.Namespace) -> int:
    if args.auto:
        return await resolve_auto(args)
    stats = await resolve(args)
    log_stats("Name history resolution completed", stats)
    return 0 if stats.completed else 2


def main() -> None:
    args = build_parser().parse_args()
    if (
        args.cache_ttl_days < 0
        or args.delay_seconds < 0
        or args.retries < 0
        or args.max_consecutive_failures < 1
        or args.limit < 0
        or args.after_user_id < 0
        or args.auto_retry_delay_seconds < 0
        or args.auto_max_retries < 0
    ):
        raise SystemExit(
            "cache TTL, delay, retries, cursor, retry delay and max retries must be non-negative; "
            "max failures must be positive"
        )
    if args.auto and args.limit == 0:
        raise SystemExit("--auto requires a positive --limit batch size")
    if args.auto and args.dry_run:
        raise SystemExit("--auto cannot be combined with --dry-run")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
