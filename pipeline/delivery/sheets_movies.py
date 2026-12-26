"""Export the public film and episode catalog from PostgreSQL."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from config.settings import MOVIES_SHEET_NAME
from database.db import AsyncSessionLocal
from database.models import Movie
from pipeline.delivery.sheets_catalog import publish_catalog
from pipeline.delivery.sheets_utils import Links, build_hyperlink_formula


def _with_original(title: str | None, original: str | None) -> str:
    if title and original and title.casefold() != original.casefold():
        return f"{title} ({original})"
    return title or original or ""


def _movie_row(movie: Movie) -> list:
    title = _with_original(movie.title, movie.original_title)
    if movie.kind == "series":
        series = _with_original(movie.series_title, movie.series_original_title)
        episode_code = "".join(
            f"{prefix}{number:02d}"
            for prefix, number in (("S", movie.season_number), ("E", movie.episode_number))
            if number is not None
        )
        episode_title = title if title.casefold() != series.casefold() else ""
        episode = " ".join(filter(None, (episode_code, episode_title)))
        title = "\n".join(filter(None, (series, episode)))

    recordings = tuple(dict.fromkeys(
        item.url for item in sorted(movie.recordings, key=lambda item: item.id) if item.url
    ))
    recording_cell = (
        Links(tuple(("Boosty", url) for url in recordings))
        if len(recordings) > 1
        else build_hyperlink_formula(next(iter(recordings), ""), "Boosty")
    )
    return [
        (movie.viewed_at.date() - date(1899, 12, 30)).days,
        title,
        movie.year,
        movie.kinopoisk_rating,
        movie.imdb_rating,
        recording_cell,
        ", ".join(sorted(tag.name for tag in movie.tags)),
    ]


async def sync_movies(*, spreadsheet=None) -> None:
    async with AsyncSessionLocal() as session:
        movies = (await session.scalars(
            select(Movie)
            .options(selectinload(Movie.tags), selectinload(Movie.recordings))
            .order_by(Movie.viewed_at.desc(), Movie.id.desc())
        )).all()
        rows = [_movie_row(movie) for movie in movies]

    publish_catalog(
        MOVIES_SHEET_NAME,
        ("ДАТА", "НАЗВАНИЕ", "ГОД", "КИНОПОИСК", "IMDb", "ЗАПИСИ", "ТЕГИ"),
        rows, spreadsheet=spreadsheet, colors=("#ff5500", "#211a16", "#2d211b"),
        column_spans=(1, 2, 1, 1, 1, 4, 2),
        date_column=True,
        centered_columns=(1, 2, 3, 4),
        # Keep the combined template width of E:F so the banner stays aligned.
        column_widths=((4, 140), (5, 110)),
        link_column=5,
    )
