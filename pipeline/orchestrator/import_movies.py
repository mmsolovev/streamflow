"""Import the watched-film list into the independent movies tables.

Usage:
    python -m pipeline.orchestrator.import_movies
    python -m pipeline.orchestrator.import_movies --source path\\to\\movies.txt
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from utils.time_utils import utc_now_naive
from database.db import AsyncSessionLocal
from database.models import Movie, MovieRecording, MovieTag

DATE_RE = re.compile(r"^(\d{2}\.\d{2}\.\d{4})\s+(.+)$")
YEAR_RE = re.compile(r"\((?:сериал\s+)?(\d{4})[^)]*\)", re.IGNORECASE)
RATING_RE = re.compile(r"(?P<kp>\d+\.\d)\s+(?P<imdb>\d+\.\d{2})(?=\s|$)")
SEASON_RE = re.compile(
    r"(?:сезон\s+(?P<season_a>\d+)\s+сер(?:ия|ии)\s+(?P<start_a>\d+)(?:-(?P<end_a>\d+))?"
    r"|(?P<season_b>\d+)\s+сезон\s+(?P<start_b>\d+)\s+сер(?:ия|ии)(?:\s+(?P<end_b>\d+))?)",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://\S+")


def _series_metadata(text: str) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for match in SEASON_RE.finditer(text):
        season = int(match.group("season_a") or match.group("season_b"))
        start = int(match.group("start_a") or match.group("start_b"))
        end = int(match.group("end_a") or match.group("end_b") or start)
        result.extend((season, episode) for episode in range(start, end + 1))
    return result


def _lost_index(path: Path) -> dict[tuple[int, int], dict]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        (int(season["season_number"]), int(episode["episode_number"])): episode
        for season in data.get("series", {}).get("seasons", [])
        for episode in season.get("episodes", [])
    }


def parse_line(line: str, lost: dict[tuple[int, int], dict]) -> list[dict]:
    match = DATE_RE.match(line.strip())
    if not match:
        return []
    viewed_at = datetime.strptime(match.group(1), "%d.%m.%Y")
    body = match.group(2).strip()
    title_match = re.match(r"(?P<title>.+?)\s+\((?P<marker>(?:сериал\s+)?\d{4}[^)]*)\)\s*(?P<rest>.*)$", body, re.IGNORECASE)
    if not title_match:
        return []
    title = title_match.group("title").strip()
    year = int(YEAR_RE.search(f"({title_match.group('marker')})").group(1))
    rest = title_match.group("rest").strip()
    urls = URL_RE.findall(rest)
    url = urls[0] if urls else None
    non_url = URL_RE.sub("", rest).strip()
    rating = RATING_RE.search(non_url)
    kp = imdb = None
    if rating:
        original_title = non_url[:rating.start()].strip() or None
        kp, imdb = float(rating.group("kp")), float(rating.group("imdb"))
        metadata = non_url[rating.end():].strip()
    else:
        original_title = non_url.split(" Сезон ", 1)[0].strip() or None
        metadata = non_url[len(original_title or ""):].strip()
    is_series = "сериал" in title_match.group("marker").casefold() or bool(SEASON_RE.search(metadata))
    if not is_series:
        return [{"viewed_at": viewed_at, "title": title, "original_title": original_title, "year": year,
                 "kind": "movie", "kinopoisk_rating": kp, "imdb_rating": imdb, "url": url,
                 "recordings": urls}]
    entries = _series_metadata(metadata)
    if not entries:
        entries = [(None, None)]
    rows = []
    for season, episode in entries:
        details = lost.get((season, episode), {}) if season and episode else {}
        episode_title = details.get("title_ru") or f"{title} — S{season:02d}E{episode:02d}" if season and episode else title
        rows.append({"viewed_at": viewed_at, "title": episode_title, "original_title": details.get("title_en") or original_title,
                     "year": year, "kind": "series", "series_title": title, "series_original_title": original_title,
                     "season_number": season,
                     "episode_number": episode, "kinopoisk_rating": kp, "imdb_rating": details.get("imdb_rating", imdb), "url": url,
                     "recordings": urls})
    return rows


async def import_file(source: Path, lost_path: Path) -> tuple[int, int]:
    lost = _lost_index(lost_path)
    rows = [row for line in source.read_text(encoding="utf-8").splitlines() if line.strip() for row in parse_line(line, lost)]
    inserted = 0
    async with AsyncSessionLocal() as session:
        for values in rows:
            movie = await session.scalar(select(Movie).where(
                Movie.viewed_at == values["viewed_at"], Movie.title == values["title"],
                Movie.season_number == values.get("season_number"), Movie.episode_number == values.get("episode_number"),
            ).limit(1))
            if movie:
                await session.refresh(movie, ["recordings"])
                current_urls = {recording.url for recording in movie.recordings}
                for url in values.get("recordings", []):
                    if url not in current_urls:
                        session.add(MovieRecording(movie_id=movie.id, url=url, created_at=utc_now_naive()))
                continue
            now = utc_now_naive()
            recording_urls = values.pop("recordings", [])
            movie = Movie(**values, created_at=now, updated_at=now)
            session.add(movie)
            await session.flush()
            session.add(MovieTag(movie_id=movie.id, name="Сериал" if movie.kind == "series" else "Фильм", created_at=now))
            for url in recording_urls:
                session.add(MovieRecording(movie_id=movie.id, url=url, created_at=now))
            inserted += 1
        await session.commit()
    return inserted, len(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path.home() / "Downloads" / "movies.txt")
    parser.add_argument("--lost", type=Path, default=Path("storage/movies/lost.json"))
    args = parser.parse_args()
    inserted, parsed = asyncio.run(import_file(args.source, args.lost))
    print(f"Movies parsed={parsed}, inserted={inserted}")


if __name__ == "__main__":
    main()
