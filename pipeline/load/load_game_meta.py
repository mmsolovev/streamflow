from __future__ import annotations

"""
Load layer: writes targeting `game_metadata_igdb` and `game_metadata_hltb` tables.
"""

from dataclasses import dataclass

from sqlalchemy import func, literal, literal_column, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import (
    Game,
    GameMetadataIGDB,
    GameMetadataHLTB,
    Tag,
    game_tags,
)


@dataclass(frozen=True, slots=True)
class EnrichmentCandidate:
    game_id: int
    game_name: str
    has_hltb: bool
    has_igdb: bool
    igdb_version: str | None = None


# Short-lived snapshot token only. No schema change or persistent version tracking.
_IGDB_VERSION = literal_column("game_metadata_igdb.xmin::text")


async def try_catalog_import(session: AsyncSession) -> bool:
    """Reserve bulk catalog writes until the caller commits or rolls back."""
    return bool(await session.scalar(select(func.pg_try_advisory_xact_lock(72403, 1))))


async def select_igdb_enrichment_candidates(
    session: AsyncSession,
    *,
    only_game_id: int = 0,
    only_game_ids: set[int] | None = None,
    limit: int = 0,
) -> list[EnrichmentCandidate]:
    """
    Finds games where IGDB metadata is missing or incomplete.
    """
    q = (
        select(Game.id, Game.name, GameMetadataHLTB.game_id.is_not(None), _IGDB_VERSION)
        .outerjoin(GameMetadataIGDB, Game.id == GameMetadataIGDB.game_id)
        .outerjoin(GameMetadataHLTB, Game.id == GameMetadataHLTB.game_id)
        .where(
            or_(
                GameMetadataIGDB.igdb_id.is_(None),
                GameMetadataIGDB.steam_url.is_(None),
                GameMetadataIGDB.steam_url == "",
                GameMetadataIGDB.description_en.is_(None),
                GameMetadataIGDB.release_date.is_(None),
            )
        )
        .order_by(Game.id)
    )

    if int(only_game_id) > 0:
        q = q.where(Game.id == int(only_game_id))
    if only_game_ids is not None:
        ids = sorted({int(key) for key in only_game_ids if int(key) > 0})
        if not ids:
            return []
        q = q.where(Game.id.in_(ids))

    if int(limit) > 0:
        q = q.limit(int(limit))

    result = await session.execute(q)
    # Incomplete IGDB rows still require enrichment, just like missing rows.
    return [EnrichmentCandidate(key, name, has_hltb, False, version)
            for key, name, has_hltb, version in result]


async def store_enrichment(session, game_id, candidate, hours, patch) -> int:
    """Apply prefetched data only if the editor has not superseded it."""
    fields = 0
    if hours is not None and not candidate.has_hltb:
        saved = await session.scalar(
            insert(GameMetadataHLTB).values(game_id=game_id, hltb_all_styles=hours)
            .on_conflict_do_nothing().returning(GameMetadataHLTB.game_id)
        )
        fields += int(saved is not None)
    if not patch:
        return fields
    if candidate.igdb_version is None:
        stmt = insert(GameMetadataIGDB).values(
            game_id=game_id, igdb_id=f"pending-{game_id}", **patch
        ).on_conflict_do_nothing()
    else:
        stmt = update(GameMetadataIGDB).where(
            GameMetadataIGDB.game_id == game_id, _IGDB_VERSION == candidate.igdb_version,
        ).values(**patch).execution_options(synchronize_session=False)
    saved = await session.scalar(stmt.returning(GameMetadataIGDB.game_id))
    if saved is not None:
        fields += len(patch)
        if patch.get("raw_payload"):
            await link_igdb_genres_and_platforms(session, game_id=game_id, payload=patch["raw_payload"])
    return fields


async def _metadata_for_update(session, model, game_id, **defaults):
    """Serialize patches even if another import is creating the row right now."""
    query = (select(model).where(model.game_id == game_id)
             .with_for_update().execution_options(populate_existing=True))
    row = await session.scalar(query)
    if row is not None:
        return row, False
    created = await session.scalar(
        insert(model).values(game_id=game_id, **defaults)
        .on_conflict_do_nothing(index_elements=[model.game_id]).returning(model)
    )
    if created is not None:
        return created, True
    return (await session.execute(query)).scalar_one(), False


async def apply_igdb_patch(session: AsyncSession, *, game_id: int, igdb_id: str | None = None, patch: dict) -> bool:
    """
    Apply patch fields to GameMetadataIGDB row. Creates row if missing.
    Returns True if anything changed.
    """
    if not patch:
        return False

    has_cover = "cover_url" in patch
    cover_url = patch.get("cover_url")
    patch = {key: value for key, value in patch.items() if key != "cover_url"}
    row, changed = await _metadata_for_update(
        session, GameMetadataIGDB, game_id, igdb_id=igdb_id or f"pending-{game_id}"
    )
    for k, v in patch.items():
        if k == "raw_payload" and isinstance(v, str):
            import json as _json
            try:
                v = _json.loads(v)
            except (ValueError, TypeError):
                v = None
        if hasattr(row, k) and getattr(row, k) != v:
            setattr(row, k, v)
            changed = True

    if changed:
        session.add(row)
    if has_cover:
        from services.media_asset_service import (
            clear_game_media_source,
            set_igdb_cover_url,
        )

        if cover_url:
            await set_igdb_cover_url(session, game_id=game_id, url=cover_url)
        else:
            await clear_game_media_source(
                session, game_id=game_id, role="cover", source="igdb"
            )
        changed = True
    return changed


async def apply_hltb_patch(session: AsyncSession, *, game_id: int, patch: dict) -> bool:
    """
    Apply patch fields to GameMetadataHLTB row. Creates row if missing.
    Returns True if anything changed.
    """
    if not patch:
        return False

    row, changed = await _metadata_for_update(session, GameMetadataHLTB, game_id)
    for k, v in patch.items():
        if hasattr(row, k) and getattr(row, k) != v:
            setattr(row, k, v)
            changed = True

    if changed:
        session.add(row)
    return changed


async def link_igdb_genres_and_platforms(
    session: AsyncSession,
    *,
    game_id: int,
    payload: dict,
) -> None:
    """
    Link genres/platforms from an IGDB raw_payload dict (GameMetadataIGDB.raw_payload)
    into the unified game_tags table. Only links rows whose target already exists;
    never inserts new targets.
    """
    if not isinstance(payload, dict):
        return
    targets = {
        (kind, name)
        for key, kind in (("genres", "genre"), ("platforms", "platform"))
        for entry in payload.get(key) or []
        if isinstance(entry, dict) and (name := (entry.get("name") or "").strip())
    }
    if targets:
        # Core INSERT ... SELECT does not trigger ORM autoflush for newly added tags.
        await session.flush()
        links = select(literal(game_id), Tag.id).where(
            tuple_(Tag.tag_type, Tag.name).in_(sorted(targets))
        ).order_by(Tag.id)
        await session.execute(
            insert(game_tags).from_select(["game_id", "tag_id"], links).on_conflict_do_nothing()
        )


__all__ = [
    "store_enrichment",
    "try_catalog_import",
    "EnrichmentCandidate",
    "apply_hltb_patch",
    "apply_igdb_patch",
    "link_igdb_genres_and_platforms",
    "select_igdb_enrichment_candidates",
]
