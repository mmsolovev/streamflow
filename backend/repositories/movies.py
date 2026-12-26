from __future__ import annotations


from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from database.models import Movie, MovieRecording, MovieTag


def _row(movie: Movie) -> dict:
    return {
        "id": movie.id,
        "viewed_at": movie.viewed_at,
        "title": movie.title,
        "original_title": movie.original_title,
        "year": movie.year,
        "kind": movie.kind,
        "series_title": movie.series_title,
        "series_original_title": movie.series_original_title,
        "season_number": movie.season_number,
        "episode_number": movie.episode_number,
        "kinopoisk_rating": float(movie.kinopoisk_rating) if movie.kinopoisk_rating is not None else None,
        "imdb_rating": float(movie.imdb_rating) if movie.imdb_rating is not None else None,
        "url": movie.url,
        "tags": [tag.name for tag in movie.tags],
        "recordings": [recording.url for recording in movie.recordings],
    }


async def list_movies(session: AsyncSession, *, limit: int, offset: int, search: str | None,
                      kind: str | None, tag: str | None, sort: str | None,
                      direction: str | None) -> tuple[list[dict], int, int, dict[str, int]]:
    base = select(Movie).where(
        or_(search is None, Movie.title.ilike(f"%{search}%"), Movie.series_title.ilike(f"%{search}%"))
    )
    if kind:
        base = base.where(Movie.kind == kind)
    if tag:
        base = base.where(select(MovieTag.id).where(MovieTag.movie_id == Movie.id, MovieTag.name == tag).exists())
    total_all_rows = (await session.execute(select(Movie))).scalars().unique().all()
    def movie_group_key(movie: Movie) -> str:
        if movie.kind == "series" and movie.series_title:
            return f"series:{' '.join(movie.series_title.split()).casefold()}"
        return f"movie:{movie.id}"

    total_group_keys = {movie_group_key(movie) for movie in total_all_rows}
    kind_counts = {
        "movie": sum(1 for movie in total_all_rows if movie.kind == "movie"),
        "series": len({movie_group_key(movie) for movie in total_all_rows if movie.kind == "series"}),
    }
    rows = (await session.execute(base.order_by(Movie.viewed_at.asc(), Movie.id.asc()))).scalars().unique().all()
    for movie in rows:
        await session.refresh(movie, ["tags", "recordings"])

    groups: dict[str, list[dict]] = {}
    for movie in rows:
        groups.setdefault(movie_group_key(movie), []).append(_row(movie))

    def group_value(group: list[dict], key: str):
        if key == "date":
            return max(item["viewed_at"] for item in group)
        if key == "title":
            return (group[0]["series_title"] if group[0]["kind"] == "series" and group[0]["series_title"] else group[0]["title"] or "").casefold()
        if key == "original":
            return next((item["series_original_title"] for item in group if item["series_original_title"]), None) or next((item["original_title"] for item in group if item["original_title"]), None)
        if key == "year":
            return next((item["year"] for item in group if item["year"] is not None), None)
        if key in {"kp", "kinopoisk"}:
            return next((item["kinopoisk_rating"] for item in group if item["kinopoisk_rating"] is not None), None)
        if key == "imdb":
            return next((item["imdb_rating"] for item in group if item["imdb_rating"] is not None), None)
        return max(item["viewed_at"] for item in group)

    sort_key = sort or "date"
    reverse = direction != "asc"
    non_null_groups = [group for group in groups.values() if group_value(group, sort_key) is not None]
    null_groups = [group for group in groups.values() if group_value(group, sort_key) is None]
    non_null_groups.sort(key=lambda group: group_value(group, sort_key), reverse=reverse)
    ordered_groups = non_null_groups + null_groups

    result: list[dict] = []
    for group in ordered_groups[offset:offset + limit]:
        first = group[0]
        is_series = first["kind"] == "series"
        episodes = sorted(
            group,
            key=lambda item: (
                item["season_number"] or 0,
                item["episode_number"] or 0,
                item["viewed_at"],
                item["id"],
            ),
        )
        representative = episodes[-1] if sort_key == "date" else episodes[0]
        tags = list(dict.fromkeys(tag for item in episodes for tag in item["tags"]))
        recordings = list(dict.fromkeys(url for item in episodes for url in item["recordings"]))
        result.append({
            **representative,
            "group_key": (
                f"series:{' '.join(first['series_title'].split()).casefold()}"
                if is_series and first["series_title"]
                else f"movie:{first['id']}"
            ),
            "title": first["series_title"] if is_series and first["series_title"] else first["title"],
            "original_title": (
                next((item["series_original_title"] for item in episodes if item["series_original_title"]), None)
                or representative["original_title"]
            ) if is_series else representative["original_title"],
            "series_title": first["series_title"] if is_series else None,
            "series_original_title": (
                next((item["series_original_title"] for item in episodes if item["series_original_title"]), None)
            ) if is_series else None,
            "season_number": None,
            "episode_number": None,
            "tags": tags,
            "recordings": recordings,
            "episode_count": len(episodes),
            "episodes": episodes,
        })
    return result, len(ordered_groups), len(total_group_keys), kind_counts


async def list_tags(session: AsyncSession) -> list[str]:
    return list((await session.execute(select(MovieTag.name).distinct().order_by(MovieTag.name))).scalars().all())


async def save_movie(session: AsyncSession, values: dict, movie: Movie | None = None) -> Movie:
    now = utc_now_naive()
    values = dict(values)
    recordings = values.pop("recordings", None)
    custom_tags = values.pop("tags", None)
    legacy_url = values.get("url")
    if recordings is None:
        recordings = [legacy_url] if legacy_url else []
    recordings = list(dict.fromkeys(str(url).strip() for url in recordings if str(url).strip()))
    if movie is None:
        movie = Movie(created_at=now)
        session.add(movie)
    for key, value in values.items():
        setattr(movie, key, value)
    movie.updated_at = now
    await session.flush()
    await session.execute(delete(MovieRecording).where(MovieRecording.movie_id == movie.id))
    for url in recordings:
        session.add(MovieRecording(movie_id=movie.id, url=url, created_at=now))
    # Kind is represented as a visible tag and can be supplemented by editors.
    await session.execute(delete(MovieTag).where(MovieTag.movie_id == movie.id))
    tag_names = ["Сериал" if movie.kind == "series" else "Фильм"]
    tag_names.extend(str(tag).strip() for tag in (custom_tags or []) if str(tag).strip())
    for name in dict.fromkeys(tag_names):
        session.add(MovieTag(movie_id=movie.id, name=name, created_at=now))
    await session.flush()
    return movie

